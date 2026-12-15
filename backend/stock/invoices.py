"""Factures client : création (sortie de stock FEFO), annulation (remise en stock), QR code."""
import base64
import io
import json

import segno
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from .audit import record
from .company import company_block
from .fiscal import format_mf, tax_breakdown
from .inventory import first_message, put, take
from .models import AuditLog, Client, CompanySettings, Invoice, InvoiceLine, Product, StockMovement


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
    quantity = serializers.IntegerField(min_value=1, error_messages={"min_value": "La quantité doit être supérieure à 0."})
    unit_price = serializers.DecimalField(
        max_digits=10, decimal_places=3, min_value=0, required=False,
        error_messages={"min_value": "Le prix ne peut pas être négatif."},
    )


class InvoiceCreateSerializer(serializers.Serializer):
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all(), required=False, allow_null=True)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True)
    lines = InvoiceLineInput(many=True, allow_empty=False, max_length=100,
                             error_messages={"empty": "Ajoutez au moins un produit."})


@transaction.atomic
def create_invoice(data, user=None):
    invoice = Invoice.objects.create(
        number=next_number(),
        client=data.get("client"),
        note=data.get("note", ""),
        created_by=user,
    )
    for i, line in enumerate(data["lines"]):
        product = line["product"]
        price = line.get("unit_price", product.sale_price)
        try:
            # Vente : FEFO, jamais un lot périmé, jamais de stock négatif. Un mouvement SALE par lot.
            take(product, line["quantity"], type=StockMovement.SALE, user=user, invoice=invoice,
                 unit_price=price, note=f"Facture {invoice.number}")
        except ValidationError as exc:
            # L'exception annule toute la facture : rien n'est sorti du stock.
            raise ValidationError({"lines": [f"Ligne {i + 1} : {first_message(exc)}"], "line": i})
        InvoiceLine.objects.create(invoice=invoice, product=product, quantity=line["quantity"],
                                   unit_price=price, tva_rate=product.tva_rate)
    return invoice


@transaction.atomic
def cancel_invoice(invoice, user=None):
    """Annulation (admin) : chaque boîte vendue revient dans son lot d'origine (mouvements SALE_RETURN)."""
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.cancelled_at:
        raise ValidationError({"detail": "Cette facture est déjà annulée."})
    for mv in invoice.movements.filter(type=StockMovement.SALE).select_related("lot", "product"):
        if mv.lot is None:
            raise ValidationError({"detail": "Un lot de cette facture a été supprimé : annulation impossible."})
        put(mv.product, mv.quantity, type=StockMovement.SALE_RETURN, lot=mv.lot, user=user, invoice=invoice,
            unit_price=mv.unit_price, note=f"Annulation facture {invoice.number}")
    invoice.cancelled_at = timezone.now()
    invoice.save(update_fields=["cancelled_at"])
    record(user, AuditLog.INVOICE_CANCELLED, invoice, {"status": ["Émise", "Annulée"], "total_ttc": invoice_totals(invoice)[1]["ttc"]})
    return invoice


class InvoiceUpdateSerializer(serializers.Serializer):
    """Correction par l'admin de l'en-tête d'une facture émise : client et note.
    Les lignes, les prix et le numéro ne bougent pas (le stock et le total restent ceux de la vente)."""

    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all(), required=False, allow_null=True,
                                                error_messages={"does_not_exist": "Ce client n'existe plus."})
    note = serializers.CharField(max_length=200, required=False, allow_blank=True,
                                 error_messages={"max_length": "200 caractères au plus."})


def client_label(client):
    return f"{client.number} · {client.full_name}" if client else "Sans client"


@transaction.atomic
def update_invoice(invoice, data, user=None):
    invoice = Invoice.objects.select_for_update().select_related("client").get(pk=invoice.pk)
    if invoice.cancelled_at:
        raise ValidationError({"detail": "Une facture annulée ne se modifie plus."})
    changes, fields = {}, []
    if "client" in data and data["client"] != invoice.client:
        changes["client"] = [client_label(invoice.client), client_label(data["client"])]
        invoice.client = data["client"]
        fields.append("client")
    if "note" in data:
        note = " ".join(data["note"].split())
        if note != invoice.note:
            changes["note"] = [invoice.note, note]
            invoice.note = note
            fields.append("note")
    if fields:
        invoice.save(update_fields=fields)
        record(user, AuditLog.INVOICE_CHANGED, invoice, changes)
    return invoice


def invoice_totals(invoice):
    return tax_breakdown((line.total, line.tva_rate) for line in invoice.lines.all())


def qr_payload(invoice, totals):
    """JSON compact lu par le QR code : de quoi vérifier la facture sans ouvrir l'application."""
    client = invoice.client
    company = CompanySettings.load()
    data = {
        "invoice": invoice.number,
        "date": timezone.localdate(invoice.created_at).isoformat(),
        "client": client.number if client else "",
        "name": client.full_name if client else "",
        "ht": str(totals["ht"]),
        "tva": str(totals["tva"]),
        "ttc": str(totals["ttc"]),
        "mf": company.matricule_fiscal,
    }
    if not company.show_tva:  # factures sans TVA : le QR ne porte que le TTC
        del data["ht"], data["tva"]
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


QR_BORDER = 4  # marge blanche obligatoire autour du code, en modules


def qr_image(payload):
    """PNG en data URI + nombre de modules par côté (sans la marge blanche).

    Correction M (15 %) : reste lisible imprimé, même un peu froissé. Le front se sert de `modules`
    pour que le code lui-même (hors marge) mesure au moins 31 mm une fois imprimé.
    """
    qr = segno.make(payload, error="m", encoding="utf-8", micro=False)
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=10, border=QR_BORDER)
    return {
        "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
        "modules": qr.symbol_size(border=0)[0],
        "border": QR_BORDER,
    }


class InvoiceLineSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_brand = serializers.CharField(source="product.brand", read_only=True)
    barcode = serializers.CharField(source="product.barcode", read_only=True)
    total = serializers.DecimalField(max_digits=12, decimal_places=3, read_only=True)

    class Meta:
        model = InvoiceLine
        fields = ["id", "product", "product_name", "product_brand", "barcode", "quantity", "unit_price", "tva_rate", "total"]


class InvoiceSerializer(serializers.ModelSerializer):
    """Liste et détail. Le détail (`context["detail"]`) ajoute l'en-tête société et le QR code."""

    lines = InvoiceLineSerializer(many=True, read_only=True)
    client = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()
    totals = serializers.SerializerMethodField()
    items = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ["id", "number", "client", "note", "created_at", "cancelled_at", "total", "totals", "items", "lines"]

    def get_client(self, obj):
        c = obj.client
        if c is None:
            return None
        return {"id": c.id, "number": c.number, "full_name": c.full_name, "matricule_fiscal": format_mf(c.matricule_fiscal)}

    def _totals(self, obj):
        if not hasattr(obj, "_totals_cache"):
            obj._totals_cache = invoice_totals(obj)
        return obj._totals_cache

    def get_total(self, obj):
        return str(self._totals(obj)[1]["ttc"])

    def get_totals(self, obj):
        rows, total = self._totals(obj)
        return {
            "ht": str(total["ht"]), "tva": str(total["tva"]), "ttc": str(total["ttc"]),
            "rates": [{k: str(v) for k, v in r.items()} for r in rows],
        }

    def get_items(self, obj):
        return sum(line.quantity for line in obj.lines.all())

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if self.context.get("detail"):
            payload = qr_payload(obj, self._totals(obj)[1])
            data["company"] = company_block()
            data["qr"] = {"payload": payload, **qr_image(payload)}
        return data
