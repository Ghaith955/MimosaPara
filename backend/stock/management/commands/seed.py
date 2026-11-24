"""Données de démonstration pour une parapharmacie.

    python manage.py seed           # ajoute les données si la base est vide
    python manage.py seed --reset   # efface et recrée tout
"""
import os
import random
import secrets
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from stock.models import Category, Lot, Product, StockMovement, Supplier

# Compte unique de l'application (développement). Changez le mot de passe avec :
#   python manage.py changepassword pharmacien
DEV_USERNAME = "pharmacien"
# Aucun mot de passe écrit dans le code : PARASTOCK_DEV_PASSWORD, sinon un mot de passe tiré au sort.
DEV_PASSWORD = os.environ.get("PARASTOCK_DEV_PASSWORD") or secrets.token_urlsafe(9)

CATEGORIES = [
    ("Soins visage", "#1F7A4D"),
    ("Solaires", "#E0A526"),
    ("Hygiène & corps", "#3E8EA8"),
    ("Bébé & maman", "#D78BA6"),
    ("Capillaires", "#8A6BBE"),
    ("Compléments", "#C8673B"),
    ("Bucco-dentaire", "#4BA3A0"),
]

SUPPLIERS = [
    ("Carthage Santé Distribution", "Sami Ben Ali", "+216 71 000 101", "Tunis", 2),
    ("Atlas Dermo", "Nadia Trabelsi", "+216 73 000 202", "Sousse", 4),
    ("Méditerranée Para", "Karim Jaziri", "+216 74 000 303", "Sfax", 5),
    ("Cap Bon Pharma Services", "Ines Gharbi", "+216 72 000 404", "Nabeul", 3),
]

# (nom, marque, catégorie, prix achat, prix vente, min, max)
PRODUCTS = [
    ("Effaclar Duo+ 40 ml", "La Roche-Posay", 0, 38.5, 54.9, 6, 30),
    ("Cicaplast Baume B5 40 ml", "La Roche-Posay", 0, 21.0, 32.5, 8, 40),
    ("Hyalu B5 Sérum 30 ml", "La Roche-Posay", 0, 72.0, 99.0, 4, 18),
    ("Sensibio H2O 500 ml", "Bioderma", 2, 31.0, 45.0, 10, 50),
    ("Atoderm Crème 500 ml", "Bioderma", 2, 33.5, 49.9, 6, 30),
    ("Cleanance Gel 400 ml", "Avène", 2, 30.0, 44.0, 6, 30),
    ("Eau Thermale Spray 300 ml", "Avène", 0, 19.5, 29.0, 10, 50),
    ("Hydrance Aqua-Gel 50 ml", "Avène", 0, 41.0, 59.0, 4, 20),
    ("Anthelios UVMune 400 SPF50+", "La Roche-Posay", 1, 49.0, 69.9, 8, 45),
    ("Photoderm Max Spray SPF50+", "Bioderma", 1, 46.0, 65.0, 8, 40),
    ("Fusion Water SPF50", "Isdin", 1, 52.0, 74.0, 6, 35),
    ("Sun Secure Fluide SPF50+", "SVR", 1, 39.0, 56.0, 6, 30),
    ("Hydra Bébé Crème 40 ml", "Mustela", 3, 24.0, 35.5, 5, 25),
    ("Gel lavant doux 500 ml", "Mustela", 3, 22.5, 33.0, 6, 30),
    ("Stelatopia Crème émolliente", "Mustela", 3, 36.0, 52.0, 4, 20),
    ("Liniment oléo-calcaire 400 ml", "A-Derma", 3, 18.0, 27.5, 6, 30),
    ("Shampooing Anaphase+ 200 ml", "Ducray", 4, 28.0, 41.0, 5, 25),
    ("Shampooing au Quinine 400 ml", "Klorane", 4, 26.5, 38.0, 5, 25),
    ("Phytocyane Ampoules x12", "Phyto", 4, 68.0, 95.0, 3, 15),
    ("Magnésium B6 x60", "Arkopharma", 5, 18.5, 28.0, 8, 40),
    ("Vitamine D3 1000 UI", "Solgar", 5, 29.0, 42.5, 6, 30),
    ("Oméga 3 x90 capsules", "Arkopharma", 5, 34.0, 49.0, 5, 25),
    ("Gum Gingidex 300 ml", "Gum", 6, 14.0, 21.5, 8, 40),
    ("Elgydium Dents sensibles", "Pierre Fabre", 6, 8.5, 13.5, 10, 50),
    ("Lait Hydratant Corps 400 ml", "CeraVe", 2, 32.0, 46.0, 6, 30),
    ("Crème Lavante Hydratante 473 ml", "CeraVe", 2, 34.0, 49.0, 6, 30),
    ("Nuxe Huile Prodigieuse 100 ml", "Nuxe", 2, 48.0, 69.0, 4, 20),
    ("Liftactiv Supreme 50 ml", "Vichy", 0, 78.0, 109.0, 3, 15),
    ("Minéral 89 Booster 50 ml", "Vichy", 0, 58.0, 82.0, 4, 20),
    ("Bariéderm Cica-Crème 40 ml", "Uriage", 0, 23.0, 34.0, 6, 30),
]


class Command(BaseCommand):
    help = "Remplit la base avec des données de démonstration de parapharmacie."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Supprime les données existantes d'abord.")

    @transaction.atomic
    def handle(self, *args, reset=False, **kwargs):
        User = get_user_model()
        if not User.objects.filter(username=DEV_USERNAME).exists():
            User.objects.create_superuser(DEV_USERNAME, "", DEV_PASSWORD, first_name="Pharmacien")
            self.stdout.write(f"Compte « {DEV_USERNAME} » créé. Mot de passe : {DEV_PASSWORD} (notez-le, il ne sera plus affiché).")

        if reset:
            StockMovement.objects.all().delete()
            Lot.objects.all().delete()
            Product.objects.all().delete()
            Category.objects.all().delete()
            Supplier.objects.all().delete()
        elif Product.objects.exists():
            self.stdout.write("La base contient déjà des produits. Utilisez --reset pour recommencer.")
            return

        rng = random.Random(42)
        today = timezone.localdate()
        now = timezone.now()

        cats = [Category.objects.create(name=n, color=c) for n, c in CATEGORIES]
        sups = [
            Supplier.objects.create(name=n, contact_name=cn, phone=ph, city=city, lead_time_days=lt,
                                    email=f"commandes@{n.split()[0].lower()}.example")
            for n, cn, ph, city, lt in SUPPLIERS
        ]

        for i, (name, brand, ci, buy, sell, lo, hi) in enumerate(PRODUCTS):
            product = Product.objects.create(
                name=name, brand=brand, category=cats[ci], supplier=sups[i % len(sups)],
                barcode=f"3{rng.randint(10**11, 10**12 - 1)}",
                purchase_price=Decimal(str(buy)), sale_price=Decimal(str(sell)),
                min_stock=lo, max_stock=hi,
                location=f"{'ABCDEFG'[ci]}{rng.randint(1, 6)}",
            )

            # Historique sur ~6 mois : réceptions mensuelles + ventes quotidiennes
            seasonal = 1.8 if ci == 1 else 1.0
            for days_ago in range(180, 0, -1):
                when = now - timedelta(days=days_ago, hours=rng.randint(0, 9))
                if days_ago % 30 == 0:
                    StockMovement.objects.create(
                        product=product, type="in", reason="purchase",
                        quantity=rng.randint(hi // 2, hi), unit_price=product.purchase_price, created_at=when,
                    )
                month = when.month
                boost = seasonal if month in (5, 6, 7, 8) else 1.0
                if rng.random() < 0.35 * boost:
                    StockMovement.objects.create(
                        product=product, type="out", reason="sale",
                        quantity=rng.randint(1, 3), unit_price=product.sale_price, created_at=when,
                    )

            # Lots en stock aujourd'hui (quantités volontairement variées)
            profile = rng.random()
            if i in (4, 18):
                lot_specs = []  # ruptures
            elif profile < 0.22:
                lot_specs = [rng.randint(1, max(lo - 1, 1))]  # stock bas
            else:
                lot_specs = [rng.randint(lo, hi // 2 + lo), rng.randint(2, hi // 3 + 2)]

            for n, qty in enumerate(lot_specs):
                if i % 7 == 3 and n == 0:
                    expiry = today + timedelta(days=rng.randint(-10, 75))  # lot à surveiller
                else:
                    expiry = today + timedelta(days=rng.randint(150, 900))
                Lot.objects.create(
                    product=product, lot_number=f"{brand[:2].upper()}{rng.randint(1000, 9999)}{chr(65 + n)}",
                    expiry_date=expiry, quantity=qty, received_at=today - timedelta(days=rng.randint(5, 120)),
                )

        self.stdout.write(self.style.SUCCESS(
            f"{Product.objects.count()} produits, {Lot.objects.count()} lots, "
            f"{StockMovement.objects.count()} mouvements créés."
        ))
