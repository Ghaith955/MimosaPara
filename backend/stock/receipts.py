"""Bons de réception fournisseur (admin et vendeuse).

Brouillon modifiable, puis validation : chaque ligne entre dans son lot par un mouvement
SUPPLIER_DELIVERY, le tout dans une seule transaction. Un bon validé ne se modifie plus.
"""
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .audit import record
from .inventory import first_message, put, receiving_lot
from .models import AuditLog, Product, Receipt, ReceiptLine, StockMovement, Supplier


def next_number(model, prefix):
    """BR2026-0001… : numérotation continue par préfixe, remise à 1 chaque année."""
    prefix = f"{prefix}{timezone.localdate().year}-"
    last = model.objects.filter(number__startswith=prefix).order_by("-number").values_list("number", flat=True).first()
    return f"{prefix}{int(last.removeprefix(prefix)) + 1 if last else 1:04d}"


def user_name(user):
    return (user.get_full_name() or user.username) if user else None


class ReceiptLineSerializer(serializers.ModelSerializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.filter(is_active=True))
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_brand = serializers.CharField(source="product.brand", read_only=True)
    quantity = serializers.IntegerField(min_value=1, error_messages={"min_value": "La quantité doit être supérieure à 0."})
    lot_number = serializers.CharField(max_length=40, required=False, allow_blank=True)
    expiry_date = serializers.DateField(error_messages={"required": "Indiquez la date de péremption.",
                                                       "null": "Indiquez la date de péremption."})
    lot_label = serializers.CharField(source="lot.lot_number", read_only=True, default=None)

    class Meta:
        model = ReceiptLine
        fields = ["id", "product", "product_name", "product_brand", "quantity", "lot_number", "expiry_date", "lot_label"]

    def validate_expiry_date(self, value):
        if value < timezone.localdate():
            raise serializers.ValidationError("Date de péremption déjà passée : ce lot ne peut pas entrer en stock.")
        return value


class ReceiptSerializer(serializers.ModelSerializer):
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(),
                                                  error_messages={"required": "Choisissez le fournisseur.",
                                                                  "null": "Choisissez le fournisseur."})
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    lines = ReceiptLineSerializer(many=True, allow_empty=False, error_messages={"empty": "Ajoutez au moins un produit."})
    created_by_name = serializers.SerializerMethodField()
    validated_by_name = serializers.SerializerMethodField()
    units = serializers.IntegerField(read_only=True, default=None)
    line_count = serializers.IntegerField(read_only=True, default=None)

    class Meta:
        model = Receipt
        fields = ["id", "number", "supplier", "supplier_name", "date", "status", "status_label", "note", "lines",
                  "units", "line_count", "created_at", "created_by_name", "validated_at", "validated_by_name"]
        read_only_fields = ["number", "status", "created_at", "validated_at"]

    def get_created_by_name(self, obj):
        return user_name(obj.created_by)

    def get_validated_by_name(self, obj):
        return user_name(obj.validated_by)

    def validate(self, attrs):
        if self.instance and self.instance.status != Receipt.DRAFT:
            raise ValidationError({"detail": "Ce bon est validé : il ne peut plus être modifié."})
        return attrs

    @transaction.atomic
    def create(self, data):
        lines = data.pop("lines")
        receipt = Receipt.objects.create(number=next_number(Receipt, "BR"), created_by=self.context["request"].user, **data)
        ReceiptLine.objects.bulk_create(ReceiptLine(receipt=receipt, **line) for line in lines)
        return receipt

    @transaction.atomic
    def update(self, receipt, data):
        lines = data.pop("lines", None)
        for key, value in data.items():
            setattr(receipt, key, value)
        receipt.save()
        if lines is not None:
            receipt.lines.all().delete()
            ReceiptLine.objects.bulk_create(ReceiptLine(receipt=receipt, **line) for line in lines)
        return receipt


@transaction.atomic
def validate_receipt(receipt, user):
    receipt = Receipt.objects.select_for_update().get(pk=receipt.pk)
    if receipt.status != Receipt.DRAFT:
        raise ValidationError({"detail": "Ce bon est déjà validé."})
    lines = list(receipt.lines.select_related("product"))
    if not lines:
        raise ValidationError({"detail": "Ce bon n'a aucune ligne."})
    for i, line in enumerate(lines):
        try:
            lot = receiving_lot(line.product, line.lot_number, line.expiry_date)
        except ValidationError as exc:
            raise ValidationError({"lines": [f"Ligne {i + 1} : {first_message(exc)}"], "line": i})
        put(line.product, line.quantity, type=StockMovement.SUPPLIER_DELIVERY, lot=lot, user=user, receipt=receipt,
            unit_price=line.product.purchase_price, note=f"Bon {receipt.number} · {receipt.supplier.name}")
        line.lot = lot
        line.save(update_fields=["lot"])
    receipt.status = Receipt.VALIDATED
    receipt.validated_at = timezone.now()
    receipt.validated_by = user
    receipt.save(update_fields=["status", "validated_at", "validated_by"])
    record(user, AuditLog.RECEIPT_VALIDATED, receipt, {
        "status": [Receipt.DRAFT, Receipt.VALIDATED], "supplier": receipt.supplier.name,
        "units": sum(line.quantity for line in lines), "lines": len(lines),
    }, label=f"{receipt.number} · {receipt.supplier.name}")
    return receipt


class ReceiptViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                     mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = ReceiptSerializer

    def get_queryset(self):
        qs = (Receipt.objects.select_related("supplier", "created_by", "validated_by")
              .prefetch_related("lines__product", "lines__lot")
              .annotate(units=Sum("lines__quantity"), line_count=Count("lines")))
        p = self.request.query_params
        if st := p.get("status"):
            qs = qs.filter(status=st)
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(number__icontains=q) | Q(supplier__name__icontains=q))
        return qs

    def destroy(self, request, *args, **kwargs):
        receipt = self.get_object()
        if receipt.status != Receipt.DRAFT:
            raise ValidationError({"detail": "Un bon validé ne se supprime pas : son stock est déjà entré."})
        receipt.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def validate(self, request, pk=None):
        validate_receipt(self.get_object(), request.user)
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)
