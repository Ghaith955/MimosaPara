"""Chaque nom de client saisi sur une facture devient une fiche client numérotée (CLT-00001…).

Deux factures au même nom (espaces et majuscules ignorés) pointent vers la même fiche.
Retour arrière : le nom complet est recopié dans l'ancien champ texte.
"""
from django.db import migrations


def names_to_clients(apps, schema_editor):
    Invoice = apps.get_model("stock", "Invoice")
    Client = apps.get_model("stock", "Client")
    by_name = {}
    for invoice in Invoice.objects.exclude(customer_name="").order_by("id"):
        key = " ".join(invoice.customer_name.split()).lower()
        client = by_name.get(key)
        if client is None:
            first, _, last = " ".join(invoice.customer_name.split()).partition(" ")
            client = Client.objects.create(first_name=first[:80], last_name=last[:80], created_at=invoice.created_at)
            client.number = f"CLT-{client.pk:05d}"
            client.save(update_fields=["number"])
            by_name[key] = client
        invoice.client = client
        invoice.save(update_fields=["client"])


def clients_to_names(apps, schema_editor):
    Invoice = apps.get_model("stock", "Invoice")
    for invoice in Invoice.objects.exclude(client=None).select_related("client"):
        invoice.customer_name = f"{invoice.client.first_name} {invoice.client.last_name}".strip()[:120]
        invoice.save(update_fields=["customer_name"])


class Migration(migrations.Migration):
    dependencies = [("stock", "0004_company_clients_tva")]

    operations = [migrations.RunPython(names_to_clients, clients_to_names)]
