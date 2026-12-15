"""Factures fournisseur (admin seulement) : regroupement des bons de livraison (BL).

Le fournisseur livre plusieurs fois dans le mois (un BL à chaque fois) puis envoie une facture : l'admin choisit
le fournisseur, voit chaque mois avec le montant des BL pas encore facturés, coche les BL que couvre la facture,
saisit son n°, son échéance et son net à payer. L'application compare ce net à payer au total calculé
(TTC des BL + timbre fiscal). Un écart n'empêche pas l'enregistrement : il est affiché et gardé dans le journal.
Une réception saisie directement comme « facture » est déjà complète : elle ne se regroupe pas.
"""
from datetime import date as Date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .audit import record
from .models import AuditLog, CompanySettings, Receipt, Supplier, SupplierInvoice
from .permissions import IsAdmin
from .receipts import amounts_by_receipt, products_of

ZERO = Decimal("0")
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre"]


def receipt_row(receipt, totals):
    t = totals[receipt.id]
    return {"id": receipt.id, "number": receipt.number, "supplier_ref": receipt.supplier_ref, "date": receipt.date,
            "due_date": receipt.due_date, "units": t["units"], "total_ht": t["total_ht"], "total_tva": t["total_tva"],
            "total": t["total_ttc"], "rates": t["rates"]}


def sum_rates(rows):
    """Base HT par taux de TVA, additionnée sur plusieurs BL."""
    acc = {}
    for row in rows:
        for r in row["rates"]:
            acc[r["rate"]] = acc.get(r["rate"], ZERO) + r["ht"]
    return [{"rate": k, "ht": v} for k, v in sorted(acc.items())]


def to_invoice(supplier_id):
    """BL validés d'un fournisseur, pas encore sur une facture."""
    return Receipt.objects.filter(status=Receipt.VALIDATED, doc_type=Receipt.BL, supplier_id=supplier_id,
                                  supplier_invoice__isnull=True)


class SupplierInvoiceSerializer(serializers.ModelSerializer):
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(),
                                                  error_messages={"required": "Choisissez le fournisseur.",
                                                                  "null": "Choisissez le fournisseur."})
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    number = serializers.CharField(max_length=40, error_messages={"blank": "Indiquez le numéro de la facture.",
                                                                 "required": "Indiquez le numéro de la facture."})
    paper_total = serializers.DecimalField(
        max_digits=12, decimal_places=3, min_value=0,
        error_messages={"required": "Indiquez le net à payer de la facture papier.",
                        "null": "Indiquez le net à payer de la facture papier.",
                        "min_value": "Le total ne peut pas être négatif.", "invalid": "Total invalide."})
    receipt_ids = serializers.ListField(child=serializers.IntegerField(), write_only=True,
                                        error_messages={"required": "Cochez au moins un bon de réception."})
    receipts = serializers.SerializerMethodField()
    computed_total = serializers.SerializerMethodField()
    total_ht = serializers.SerializerMethodField()
    total_tva = serializers.SerializerMethodField()
    rates = serializers.SerializerMethodField()
    gap = serializers.SerializerMethodField()
    matches = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SupplierInvoice
        fields = ["id", "number", "supplier", "supplier_name", "date", "due_date", "paper_total", "timbre", "note",
                  "receipt_ids", "receipts", "total_ht", "total_tva", "rates", "computed_total", "gap", "matches",
                  "created_at", "created_by_name"]
        read_only_fields = ["created_at", "timbre"]
        validators = []  # l'unicité (fournisseur, n°) est vérifiée dans validate() avec un message français

    def _rows(self, obj):
        cache = self.context.setdefault("_rows", {})
        if obj.pk not in cache:
            receipts = sorted(obj.receipts.all(), key=lambda r: (r.date, r.id))
            totals = amounts_by_receipt(receipts)
            cache[obj.pk] = [receipt_row(r, totals) for r in receipts]
        return cache[obj.pk]

    def get_receipts(self, obj):
        return self._rows(obj)

    def get_total_ht(self, obj):
        return sum((r["total_ht"] for r in self._rows(obj)), ZERO)

    def get_rates(self, obj):
        return sum_rates(self._rows(obj))

    def get_total_tva(self, obj):
        return sum((r["total_tva"] for r in self._rows(obj)), ZERO)

    def get_computed_total(self, obj):
        """TTC des BL + timbre fiscal de la facture : à comparer au net à payer du papier."""
        return sum((r["total"] for r in self._rows(obj)), ZERO) + obj.timbre

    def get_gap(self, obj):
        return obj.paper_total - self.get_computed_total(obj)

    def get_matches(self, obj):
        return self.get_gap(obj) == 0

    def get_created_by_name(self, obj):
        return (obj.created_by.get_full_name() or obj.created_by.username) if obj.created_by else None

    def validate_receipt_ids(self, ids):
        if not ids:
            raise serializers.ValidationError("Cochez au moins un bon de réception.")
        return list(dict.fromkeys(ids))

    def validate(self, attrs):
        if attrs.get("due_date") and attrs["due_date"] < attrs.get("date", timezone.localdate()):
            raise ValidationError({"due_date": "L'échéance ne peut pas précéder la date de la facture."})
        same = SupplierInvoice.objects.filter(supplier=attrs["supplier"], number__iexact=attrs["number"].strip())
        if same.exists():
            raise ValidationError({"number": f"La facture {attrs['number'].strip()} de {attrs['supplier'].name} est déjà saisie."})
        attrs["number"] = attrs["number"].strip()
        return attrs

    @transaction.atomic
    def create(self, data):
        ids = data.pop("receipt_ids")
        # Verrou : deux admins ne peuvent pas facturer le même bon en même temps.
        receipts = list(Receipt.objects.select_for_update().filter(id__in=ids))
        if len(receipts) != len(ids):
            raise ValidationError({"receipt_ids": "Un des bons cochés n'existe plus."})
        for r in receipts:
            if r.status != Receipt.VALIDATED:
                raise ValidationError({"receipt_ids": f"Le bon {r.number} n'est pas validé."})
            if r.doc_type != Receipt.BL:
                raise ValidationError({"receipt_ids": f"{r.number} est une facture : seuls les bons de livraison se regroupent."})
            if r.supplier_id != data["supplier"].id:
                raise ValidationError({"receipt_ids": f"Le bon {r.number} n'est pas de {data['supplier'].name}."})
            if r.supplier_invoice_id:
                raise ValidationError({"receipt_ids": f"Le bon {r.number} est déjà sur une facture."})
        user = self.context["request"].user
        invoice = SupplierInvoice.objects.create(created_by=user, timbre=CompanySettings.load().timbre_fiscal, **data)
        Receipt.objects.filter(id__in=ids).update(supplier_invoice=invoice)
        totals = amounts_by_receipt(receipts)
        computed = sum((t["total_ttc"] for t in totals.values()), ZERO) + invoice.timbre
        record(user, AuditLog.SUPPLIER_INVOICE, invoice, {
            "supplier": invoice.supplier.name, "paper_total": invoice.paper_total, "computed_total": computed,
            "gap": invoice.paper_total - computed, "receipts": ", ".join(sorted(r.number for r in receipts)),
        }, label=f"{invoice.supplier.name} · {invoice.number}")
        return invoice


class SupplierInvoiceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                             mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = SupplierInvoiceSerializer
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_queryset(self):
        qs = SupplierInvoice.objects.select_related("supplier", "created_by").prefetch_related("receipts")
        p = self.request.query_params
        if s := p.get("supplier"):
            qs = qs.filter(supplier_id=s) if s.isdigit() else qs.none()
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(number__icontains=q) | Q(supplier__name__icontains=q))
        return qs

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        invoice = ser.save()
        out = self.get_serializer(self.get_queryset().get(pk=invoice.pk))
        return Response(out.data, status=status.HTTP_201_CREATED)

    def destroy(self, request, *args, **kwargs):
        invoice = self.get_object()
        record(request.user, AuditLog.SUPPLIER_INVOICE, invoice, {"status": ["Saisie", "Supprimée"], "paper_total": invoice.paper_total},
               label=f"{invoice.supplier.name} · {invoice.number}")
        invoice.delete()  # les bons redeviennent « à facturer » (SET_NULL)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _period(self, request):
        """BL validés d'un fournisseur, pas encore facturés, livrés entre date_from et date_to (inclus)."""
        from .views import date_param, int_param

        p = request.query_params
        if not p.get("supplier"):
            raise ValidationError({"supplier": "Choisissez le fournisseur."})
        qs = to_invoice(int_param(p["supplier"], "supplier", 1, 2**31))
        if d := p.get("date_from"):
            qs = qs.filter(date__gte=date_param(d, "date_from"))
        if d := p.get("date_to"):
            qs = qs.filter(date__lte=date_param(d, "date_to"))
        return qs

    @action(detail=False, methods=["get"])
    def candidates(self, request):
        """Bons validés d'un fournisseur, pas encore facturés, sur une période : ce que la facture peut couvrir."""
        receipts = list(self._period(request).order_by("date", "id"))
        totals = amounts_by_receipt(receipts)
        return Response([receipt_row(r, totals) for r in receipts])

    @action(detail=False, methods=["get"])
    def products(self, request):
        """Tous les produits livrés par ce fournisseur sur la période (BL pas encore facturés) :
        quantité et montant HT additionnés par produit, avec les BL où il apparaît."""
        return Response(products_of(self._period(request)))

    @action(detail=False, methods=["get"])
    def months(self, request):
        """Exercice d'un fournisseur : les douze mois de l'année, chacun avec le nombre et le montant TTC
        des BL pas encore facturés, et le total. `years` : les exercices où il reste des BL à facturer."""
        from calendar import monthrange

        from .views import int_param

        p = request.query_params
        if not p.get("supplier"):
            raise ValidationError({"supplier": "Choisissez le fournisseur."})
        pending = to_invoice(int_param(p["supplier"], "supplier", 1, 2**31))
        year = int_param(p.get("year", timezone.localdate().year), "year", 2000, 2100)
        receipts = list(pending.filter(date__year=year).order_by("date", "id"))
        totals = amounts_by_receipt(receipts)
        months = {mo: {"count": 0, "total": ZERO} for mo in range(1, 13)}
        for r in receipts:
            months[r.date.month]["count"] += 1
            months[r.date.month]["total"] += totals[r.id]["total_ttc"]
        years = sorted({d.year for d in pending.dates("date", "year")} | {timezone.localdate().year, year}, reverse=True)
        return Response({
            "year": year, "years": years,
            "count": sum(m["count"] for m in months.values()), "total": sum((m["total"] for m in months.values()), ZERO),
            "months": [{
                "month": f"{year}-{mo:02d}", "label": MONTHS[mo - 1].capitalize(), "count": m["count"], "total": m["total"],
                "date_from": Date(year, mo, 1), "date_to": Date(year, mo, monthrange(year, mo)[1]),
            } for mo, m in months.items()],
        })
