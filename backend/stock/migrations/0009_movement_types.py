"""Anciens mouvements (in / out / adjust + motif) → nouveaux types.

    in  + purchase          → SUPPLIER_DELIVERY
    in  + return            → SALE_RETURN (annulation de facture, retour client)
    in  + autre motif       → ADJUSTMENT (+), motif conservé
    out + sale              → SALE
    out + expired / damaged → ADJUSTMENT (−), motif conservé, quantité passée en négatif
    adjust                  → ADJUSTMENT (déjà signé), motif « inventaire »

Les quantités des lots ne bougent pas : seule l'étiquette des mouvements change.
"""
from django.db import migrations
from django.db.models import F


def forwards(apps, schema_editor):
    M = apps.get_model("stock", "StockMovement")
    M.objects.filter(type="in", reason="purchase").update(type="SUPPLIER_DELIVERY", reason="")
    M.objects.filter(type="in", reason="return").update(type="SALE_RETURN", reason="")
    M.objects.filter(type="in").update(type="ADJUSTMENT")
    M.objects.filter(type="out", reason="sale").update(type="SALE", reason="")
    M.objects.filter(type="out").update(type="ADJUSTMENT", quantity=-F("quantity"))
    M.objects.filter(type="adjust").update(type="ADJUSTMENT", reason="inventory")
    # Motifs hors liste des ajustements (ex. « purchase » sur une entrée sans facture) → « Autre »
    valid = {"inventory", "expired", "damaged", "customer_return", "other"}
    M.objects.filter(type="ADJUSTMENT").exclude(reason__in=valid).update(reason="other")


def backwards(apps, schema_editor):
    M = apps.get_model("stock", "StockMovement")
    M.objects.filter(type="SUPPLIER_DELIVERY").update(type="in", reason="purchase")
    M.objects.filter(type__in=["SALE_RETURN", "LOAN_IN", "LOAN_RETURN_RECEIVED"]).update(type="in", reason="return")
    M.objects.filter(type__in=["SALE", "LOAN_OUT", "LOAN_RETURN_SENT"]).update(type="out", reason="sale")
    M.objects.filter(type="ADJUSTMENT", reason__in=["expired", "damaged"], quantity__lt=0).update(
        type="out", quantity=-F("quantity")
    )
    M.objects.filter(type="ADJUSTMENT").update(type="adjust", reason="inventory")


class Migration(migrations.Migration):
    dependencies = [("stock", "0008_partners_receipts_loans")]

    operations = [migrations.RunPython(forwards, backwards)]
