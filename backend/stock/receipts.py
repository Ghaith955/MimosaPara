"""Réceptions fournisseur (admin et vendeuse) : bon de livraison (BL) ou facture.

Brouillon modifiable, puis validation : chaque ligne entre dans son lot par un mouvement
SUPPLIER_DELIVERY, le tout dans une seule transaction. Un bon validé ne se modifie plus.
Chaque ligne porte son prix d'achat HT et sa TVA (ceux du papier) : le total TTC se compare au
net à payer imprimé. Une facture ajoute le timbre fiscal (Paramètres) ; un BL n'en a pas.
"""
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .audit import record
from .inventory import first_message, put, receiving_lot
from .models import AuditLog, CompanySettings, Product, Receipt, ReceiptLine, StockMovement, Supplier

MILLIME = Decimal("0.001")


def line_ht(qty, price, discount=0):
    """Sous-total HT d'une ligne : quantité × prix HT, moins la remise %, au millime."""
    return (Decimal(qty) * (price or 0) * (1 - Decimal(discount or 0) / 100)).quantize(MILLIME)


def net_price(price, discount=0):
    """Prix d'achat unitaire après remise (celui qui entre en stock)."""
    return ((price or Decimal("0")) * (1 - Decimal(discount or 0) / 100)).quantize(MILLIME)


def amounts(lines, timbre=Decimal("0")):
    """Totaux d'un document à partir de ses lignes (quantité, prix HT, TVA, remise %) :
    HT, TVA, timbre, TTC, unités, et la base HT par taux de TVA (« HT 7 % », « HT 19 % »…)."""
    ht = tva = Decimal("0")
    units = 0
    rates = defaultdict(lambda: Decimal("0"))
    for qty, price, rate, *rest in lines:
        base = line_ht(qty, price, rest[0] if rest else 0)
        ht += base
        tva += base * (rate or 0) / 100
        rates[Decimal(rate or 0).quantize(Decimal("0.01"))] += base
        units += qty
    ht, tva = ht.quantize(MILLIME), tva.quantize(MILLIME)
    return {"total_ht": ht, "total_tva": tva, "timbre": timbre, "total_ttc": ht + tva + timbre, "units": units,
            "rates": [{"rate": r, "ht": v} for r, v in sorted(rates.items())]}


def receipt_amounts(receipt):
    """Totaux d'un bon (lignes déjà chargées par prefetch_related)."""
    return amounts(((l.quantity, l.unit_price, l.tva_rate, l.discount) for l in receipt.lines.all()), receipt.timbre)


def amounts_by_receipt(receipts):
    """{id: totaux} pour plusieurs bons, en une requête sur les lignes."""
    rows = defaultdict(list)
    for rid, qty, price, rate, disc in ReceiptLine.objects.filter(receipt__in=receipts).values_list(
            "receipt_id", "quantity", "unit_price", "tva_rate", "discount"):
        rows[rid].append((qty, price, rate, disc))
    return {r.id: amounts(rows[r.id], r.timbre) for r in receipts}


def products_of(receipts):
    """Produits de ces réceptions, additionnés par produit : quantité, montant HT (remise comprise),
    prix moyen, et le dernier prix / TVA / remise du papier (pour reprendre la ligne), avec les N° des documents."""
    lines = (ReceiptLine.objects.filter(receipt__in=receipts).select_related("product", "receipt")
             .order_by("product__name", "receipt__date", "id"))
    acc = {}
    for line in lines:
        row = acc.setdefault(line.product_id, {
            "product": line.product_id, "name": line.product.name, "brand": line.product.brand,
            "barcode": line.product.barcode, "quantity": 0, "total_ht": Decimal("0"), "bl": [],
        })
        row["quantity"] += line.quantity
        row["total_ht"] += line_ht(line.quantity, line.unit_price, line.discount)
        row.update(unit_price=line.unit_price, tva_rate=line.tva_rate, discount=line.discount)  # le plus récent gagne
        ref = line.receipt.supplier_ref or line.receipt.number
        if ref not in row["bl"]:
            row["bl"].append(ref)
    rows = list(acc.values())
    for row in rows:
        row["avg_price"] = (row["total_ht"] / row["quantity"]).quantize(MILLIME) if row["quantity"] else Decimal("0")
    return rows


def find_operator(code):
    """Compte actif dont le code opérateur est `code` (sans tenir compte des majuscules), ou None."""
    from .models import UserProfile

    code = (code or "").strip()
    if not code:
        return None
    profile = (UserProfile.objects.select_related("user")
               .filter(operator_code__iexact=code, user__is_active=True).first())
    return profile.user if profile else None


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
    # Vides : prix d'achat et TVA de la fiche produit. Le papier fait foi : on peut les changer ligne par ligne.
    unit_price = serializers.DecimalField(
        max_digits=10, decimal_places=3, min_value=0, required=False, allow_null=True,
        error_messages={"min_value": "Le prix ne peut pas être négatif.", "invalid": "Prix invalide."})
    tva_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False, allow_null=True,
        error_messages={"min_value": "TVA entre 0 et 100 %%.", "max_value": "TVA entre 0 et 100 %%.",
                        "invalid": "Taux de TVA invalide."})
    discount = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False, default=Decimal("0"),
        error_messages={"min_value": "Remise entre 0 et 100 %%.", "max_value": "Remise entre 0 et 100 %%.",
                        "invalid": "Remise invalide."})
    barcode = serializers.CharField(source="product.barcode", read_only=True)
    stock = serializers.SerializerMethodField()
    sale_price = serializers.DecimalField(source="product.sale_price", max_digits=10, decimal_places=3, read_only=True)
    subtotal = serializers.SerializerMethodField()

    class Meta:
        model = ReceiptLine
        fields = ["id", "product", "product_name", "product_brand", "barcode", "stock", "sale_price", "quantity",
                  "unit_price", "tva_rate", "discount", "subtotal", "lot_number", "expiry_date", "lot_label"]

    def get_stock(self, obj):
        return sum(l.quantity for l in obj.product.lots.all())

    def get_subtotal(self, obj):
        return line_ht(obj.quantity, obj.unit_price, obj.discount)

    def validate(self, attrs):
        product = attrs["product"]
        if attrs.get("unit_price") is None:
            attrs["unit_price"] = product.purchase_price
        if attrs.get("tva_rate") is None:
            attrs["tva_rate"] = product.tva_rate
        return attrs

    def validate_expiry_date(self, value):
        if value < timezone.localdate():
            raise serializers.ValidationError("Date de péremption déjà passée : ce lot ne peut pas entrer en stock.")
        return value


class ReceiptSerializer(serializers.ModelSerializer):
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(), required=False, allow_null=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True, default=None)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    doc_type = serializers.ChoiceField(choices=Receipt.DOC_TYPES, required=False,
                                       error_messages={"invalid_choice": "Choisissez bon de livraison ou facture."})
    doc_type_label = serializers.CharField(source="get_doc_type_display", read_only=True)
    paper_total = serializers.DecimalField(
        max_digits=12, decimal_places=3, min_value=0, required=False, allow_null=True,
        error_messages={"min_value": "Le total ne peut pas être négatif.", "invalid": "Total invalide."})
    totals = serializers.SerializerMethodField()
    supplier_invoice = serializers.SerializerMethodField()
    lines = ReceiptLineSerializer(many=True, allow_empty=False, error_messages={"empty": "Ajoutez au moins un produit."})
    created_by_name = serializers.SerializerMethodField()
    validated_by_name = serializers.SerializerMethodField()
    # Code opérateur tapé à la saisie ; vide = le compte connecté.
    operator_code = serializers.CharField(max_length=10, required=False, allow_blank=True, write_only=True)
    operator_name = serializers.SerializerMethodField()
    units = serializers.IntegerField(read_only=True, default=None)
    line_count = serializers.IntegerField(read_only=True, default=None)

    class Meta:
        model = Receipt
        fields = ["id", "number", "doc_type", "doc_type_label", "supplier_ref", "supplier", "supplier_name", "date",
                  "due_date", "paper_total", "timbre", "totals", "status", "status_label", "note", "lines", "units",
                  "line_count", "supplier_invoice", "created_at", "created_by_name", "validated_at", "validated_by_name",
                  "operator_code", "operator_name"]
        read_only_fields = ["number", "status", "timbre", "created_at", "validated_at"]

    def get_totals(self, obj):
        t = receipt_amounts(obj)
        t["gap"] = None if obj.paper_total is None else obj.paper_total - t["total_ttc"]
        t["matches"] = t["gap"] == 0 if t["gap"] is not None else None
        return t

    def get_supplier_invoice(self, obj):
        """Facture fournisseur qui regroupe ce BL ; une facture saisie directement est déjà « facturée »."""
        inv = obj.supplier_invoice
        if inv:
            return {"id": inv.id, "number": inv.number}
        return None

    def get_operator_name(self, obj):
        return user_name(obj.operator or obj.created_by)

    def get_created_by_name(self, obj):
        return user_name(obj.created_by)

    def get_validated_by_name(self, obj):
        return user_name(obj.validated_by)

    def validate(self, attrs):
        if self.instance and self.instance.status != Receipt.DRAFT:
            raise ValidationError({"detail": "Ce bon est validé : il ne peut plus être modifié."})
        get = lambda f, d=None: attrs.get(f, getattr(self.instance, f, d) if self.instance else d)  # noqa: E731
        doc_type = get("doc_type", Receipt.BL)
        if doc_type == Receipt.FACTURE and not get("supplier"):
            raise ValidationError({"supplier": "Une facture doit avoir un fournisseur."})
        day, due = get("date", timezone.localdate()), get("due_date")
        if due and day and due < day:
            raise ValidationError({"due_date": "L'échéance ne peut pas précéder la date du document."})
        if "supplier_ref" in attrs:
            attrs["supplier_ref"] = attrs["supplier_ref"].strip()
        code = attrs.pop("operator_code", None)
        if code is not None and code.strip():
            operator = find_operator(code)
            if operator is None:
                raise ValidationError({"operator_code": "Code opérateur inconnu."})
            attrs["operator"] = operator
        elif not self.instance:
            attrs["operator"] = self.context["request"].user
        # Timbre fiscal : sur une facture seulement, au montant des Paramètres du jour de la saisie.
        if "doc_type" in attrs or not self.instance:
            attrs["timbre"] = CompanySettings.load().timbre_fiscal if doc_type == Receipt.FACTURE else Decimal("0")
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
    who = receipt.supplier.name if receipt.supplier else "Sans fournisseur"
    for i, line in enumerate(lines):
        try:
            lot = receiving_lot(line.product, line.lot_number, line.expiry_date)
        except ValidationError as exc:
            raise ValidationError({"lines": [f"Ligne {i + 1} : {first_message(exc)}"], "line": i})
        price = net_price(line.unit_price if line.unit_price is not None else line.product.purchase_price, line.discount)
        ref = f" ({receipt.get_doc_type_display()} {receipt.supplier_ref})" if receipt.supplier_ref else ""
        put(line.product, line.quantity, type=StockMovement.SUPPLIER_DELIVERY, lot=lot, user=user, receipt=receipt,
            unit_price=price, note=f"Bon {receipt.number}{ref} · {who}"[:200])
        line.lot = lot
        line.save(update_fields=["lot"])
    receipt.status = Receipt.VALIDATED
    receipt.validated_at = timezone.now()
    receipt.validated_by = user
    receipt.save(update_fields=["status", "validated_at", "validated_by"])
    t = amounts(((l.quantity, l.unit_price, l.tva_rate, l.discount) for l in lines), receipt.timbre)
    changes = {"status": [Receipt.DRAFT, Receipt.VALIDATED], "supplier": who, "doc_type": receipt.get_doc_type_display(),
               "units": t["units"], "lines": len(lines), "total_ttc": t["total_ttc"],
               "operator": user_name(receipt.operator or receipt.created_by)}
    if receipt.paper_total is not None:
        changes.update(paper_total=receipt.paper_total, gap=receipt.paper_total - t["total_ttc"])
    record(user, AuditLog.RECEIPT_VALIDATED, receipt, changes, label=f"{receipt.number} · {who}")
    return receipt


class ReceiptViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                     mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = ReceiptSerializer

    def get_queryset(self):
        qs = (Receipt.objects.select_related("supplier", "created_by", "validated_by", "supplier_invoice", "operator")
              .prefetch_related("lines__product__lots", "lines__lot")
              .annotate(units=Sum("lines__quantity"), line_count=Count("lines")))
        p = self.request.query_params
        if st := p.get("status"):
            qs = qs.filter(status=st)
        if t := p.get("doc_type"):
            qs = qs.filter(doc_type=t)
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(number__icontains=q) | Q(supplier__name__icontains=q) | Q(supplier__code__iexact=q)
                           | Q(supplier_ref__icontains=q))
        return qs

    def destroy(self, request, *args, **kwargs):
        receipt = self.get_object()
        if receipt.status != Receipt.DRAFT:
            raise ValidationError({"detail": "Un bon validé ne se supprime pas : son stock est déjà entré."})
        receipt.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"])
    def defaults(self, request):
        """Valeurs utiles à la saisie (pour la vendeuse aussi, qui ne lit pas les Paramètres)."""
        return Response({"timbre_fiscal": CompanySettings.load().timbre_fiscal})

    @action(detail=False, methods=["get"], url_path="supplier-products")
    def supplier_products(self, request):
        """Saisie : tout ce que ce fournisseur a livré (réceptions validées, BL et factures) entre deux dates,
        additionné par produit, pour le revoir ou le reprendre en lignes."""
        from .views import date_param, int_param

        p = request.query_params
        if not p.get("supplier"):
            raise ValidationError({"supplier": "Choisissez le fournisseur."})
        qs = Receipt.objects.filter(status=Receipt.VALIDATED, supplier_id=int_param(p["supplier"], "supplier", 1, 2**31))
        if d := p.get("date_from"):
            qs = qs.filter(date__gte=date_param(d, "date_from"))
        if d := p.get("date_to"):
            qs = qs.filter(date__lte=date_param(d, "date_to"))
        return Response(products_of(qs))

    @action(detail=True, methods=["post"])
    def validate(self, request, pk=None):
        validate_receipt(self.get_object(), request.user)
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)
