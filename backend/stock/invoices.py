"""Factures client : création (sortie de stock FEFO) et annulation (remise en stock)."""
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import Invoice, InvoiceLine, Lot, Product, StockMovement
from .serializers import StockMovementSerializer


def next_number():
    """F2026-0001, F2026-0002… numérotation continue, remise à 1 chaque année."""
    prefix = f"F{timezone.localdate().year}-"
    last = (
        Invoice.objects.filter(number__startswith=prefix)
        .order_by("-number")
        .values_list("number", flat=True)
        .first()
    )
    return f"{prefix}{int(last.removeprefix(prefix)) + 1 if last else 1:04d}"


class InvoiceLineInput(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.filter(is_active=True))
    quantity = serializers.IntegerField(min_value=1)
    unit_price = serializers.DecimalField(max_digits=10, decimal_places=3, min_value=0, required=False)


class InvoiceCreateSerializer(serializers.Serializer):
    customer_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True)
    lines = InvoiceLineInput(many=True, allow_empty=False, max_length=100)


@transaction.atomic
def create_invoice(data):
    invoice = Invoice.objects.create(
        number=next_number(),
        customer_name=data.get("customer_name", ""),
        note=data.get("note", ""),
    )
    for i, line in enumerate(data["lines"]):
        product = line["product"]
        price = line.get("unit_price", product.sale_price)
        # Même règles qu'une vente saisie à la main : FEFO, jamais un lot périmé, pas de survente.
        mv = StockMovementSerializer(data={
            "product": product.id, "type": StockMovement.OUT, "reason": "sale",
            "quantity": line["quantity"], "unit_price": price, "note": f"Facture {invoice.number}",
        })
        if not mv.is_valid():
            detail = next(iter(mv.errors.values()))[0]
            # L'exception annule toute la facture : rien n'est sorti du stock.
            raise serializers.ValidationError({"lines": [f"Ligne {i + 1} · {product.name} : {detail}"], "line": i})
        mv.save(invoice=invoice)
        InvoiceLine.objects.create(invoice=invoice, product=product, quantity=line["quantity"], unit_price=price)
    return invoice


@transaction.atomic
def cancel_invoice(invoice):
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.cancelled_at:
        raise serializers.ValidationError({"detail": "Cette facture est déjà annulée."})
    for mv in invoice.movements.filter(type=StockMovement.OUT).select_related("lot"):
        if mv.lot is None:
            raise serializers.ValidationError({"detail": "Un lot de cette facture a été supprimé : annulation impossible."})
        lot = Lot.objects.select_for_update().get(pk=mv.lot_id)
        lot.quantity += mv.quantity
        lot.save(update_fields=["quantity"])
        StockMovement.objects.create(
            product=mv.product, lot=lot, type=StockMovement.IN, reason="return", quantity=mv.quantity,
            unit_price=mv.unit_price, note=f"Annulation facture {invoice.number}", invoice=invoice,
        )
    invoice.cancelled_at = timezone.now()
    invoice.save(update_fields=["cancelled_at"])
    return invoice


class InvoiceLineSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_brand = serializers.CharField(source="product.brand", read_only=True)
    barcode = serializers.CharField(source="product.barcode", read_only=True)
    total = serializers.DecimalField(max_digits=12, decimal_places=3, read_only=True)

    class Meta:
        model = InvoiceLine
        fields = ["id", "product", "product_name", "product_brand", "barcode", "quantity", "unit_price", "total"]


class InvoiceSerializer(serializers.ModelSerializer):
    lines = InvoiceLineSerializer(many=True, read_only=True)
    total = serializers.DecimalField(max_digits=12, decimal_places=3, read_only=True)
    items = serializers.SerializerMethodField()
    shop = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ["id", "number", "customer_name", "note", "created_at", "cancelled_at", "total", "items", "lines", "shop"]

    def get_items(self, obj):
        return sum(line.quantity for line in obj.lines.all())

    def get_shop(self, obj):
        # Coordonnées imprimées en tête de facture (backend/.env).
        return settings.SHOP
