"""Données de départ de Mimosa Para.

    python manage.py seed           # crée ce qui manque (sans toucher à l'existant)
    python manage.py seed --reset   # efface les données métier (pas les comptes) puis recrée

Crée : 1 admin, 1 vendeuse, 1 fournisseur, 2 parapharmacies partenaires, 5 produits avec photo.
Le stock des produits entre par un bon de réception validé (mouvements SUPPLIER_DELIVERY),
comme en vrai : aucune quantité n'est écrite directement dans les lots.

Mots de passe : variables PARASTOCK_ADMIN_PASSWORD et PARASTOCK_VENDEUSE_PASSWORD si elles
existent, sinon tirés au sort et affichés une seule fois. Un compte existant n'est jamais modifié.
"""
import io
import os
import secrets
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from stock.images import normalize_product_image
from stock.models import (
    AuditLog, Category, Client, CompanySettings, Invoice, InvoiceLine, Loan, LoanLine, Lot, PartnerParapharmacy,
    PriceHistory, Product, Receipt, ReceiptLine, StockMovement, Supplier,
)
from stock.receipts import next_number, validate_receipt

ACCOUNTS = [
    # (identifiant, prénom, admin ?, variable du mot de passe)
    ("pharmacien", "Pharmacien", True, "PARASTOCK_ADMIN_PASSWORD"),
    ("vendeuse", "Vendeuse", False, "PARASTOCK_VENDEUSE_PASSWORD"),
]

CATEGORIES = [("Soins visage", "#1F7A4D"), ("Solaires", "#E0A526"), ("Hygiène & corps", "#3E8EA8")]
# Installation chez un client (seed --base) : rayons habituels d'une parapharmacie, sans données de démo
BASE_CATEGORIES = CATEGORIES + [("Bébé & maman", "#D78BA6"), ("Capillaires", "#8A6BBE"),
                                ("Compléments", "#C8673B"), ("Bucco-dentaire", "#4BA3A0")]

SUPPLIER = {"name": "Carthage Santé Distribution", "contact_name": "Service commandes", "phone": "+216 71 000 101",
            "email": "commandes@carthage-sante.example", "city": "Tunis", "lead_time_days": 2}

PARTNERS = [
    {"name": "Parapharmacie El Amen", "contact_name": "Mme Salma", "phone": "+216 71 000 201", "address": "Menzah 6, Ariana"},
    {"name": "Parapharmacie Ennour", "contact_name": "M. Karim", "phone": "+216 71 000 202", "address": "Lac 2, Tunis"},
]

# (nom, marque, catégorie, code-barres, prix achat, prix vente TTC, min, max, quantité reçue, mois avant péremption)
PRODUCTS = [
    ("Crème hydratante 50 ml", "Mimosa Lab", 0, "6190000000011", "24.500", "35.900", 5, 30, 18, 20),
    ("Sérum éclat vitamine C 30 ml", "Mimosa Lab", 0, "6190000000028", "39.000", "56.000", 4, 20, 9, 14),
    ("Fluide solaire SPF50+ 50 ml", "Soleil Doux", 1, "6190000000035", "31.000", "44.500", 6, 30, 24, 18),
    ("Gel douche surgras 400 ml", "Douceur Pure", 2, "6190000000042", "11.500", "16.900", 8, 40, 30, 24),
    ("Lait corps karité 250 ml", "Douceur Pure", 2, "6190000000059", "15.000", "22.000", 6, 30, 4, 10),
]


def _font(names, size):
    """Police système si elle existe (Linux : DejaVu, Windows : Arial), sinon celle de Pillow."""
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def product_picture(name, brand, color):
    """Visuel de démonstration : flacon stylisé aux couleurs de la catégorie, nom du produit."""
    img = Image.new("RGB", (800, 800), "#F3F7F4")
    draw = ImageDraw.Draw(img)
    rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    draw.rounded_rectangle((300, 150, 500, 640), radius=60, fill=rgb)
    draw.rounded_rectangle((345, 90, 455, 160), radius=18, fill="#0E3B2C")
    draw.rounded_rectangle((320, 330, 480, 520), radius=16, fill="#FFFFFF")
    font, small = _font(("DejaVuSans-Bold.ttf", "arialbd.ttf"), 34), _font(("DejaVuSans.ttf", "arial.ttf"), 28)
    initials = "".join(w[0] for w in brand.split()[:2]).upper()
    draw.text((400, 425), initials, fill=rgb, font=font, anchor="mm")
    draw.text((400, 705), brand, fill="#0E3B2C", font=font, anchor="mm")
    draw.text((400, 750), name[:34], fill="#4F6359", font=small, anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return buf


class Command(BaseCommand):
    help = "Crée les comptes et les données de départ de Mimosa Para."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true",
                            help="Efface les données métier (produits, stock, factures, prêts…) avant de recréer. Les comptes restent.")
        parser.add_argument("--base", action="store_true",
                            help="Installation client : catégories et paramètres seulement (ni comptes, ni données de démo).")

    @transaction.atomic
    def handle(self, *args, reset=False, base=False, **kwargs):
        if base:
            CompanySettings.load()
            for name, color in BASE_CATEGORIES:
                Category.objects.get_or_create(name=name, defaults={"color": color})
            self.stdout.write(self.style.SUCCESS(f"{Category.objects.count()} catégories prêtes."))
            return
        User = get_user_model()
        accounts = {}
        for username, first_name, admin, env in ACCOUNTS:
            user = User.objects.filter(username=username).first()
            if user is None:
                password = os.environ.get(env) or (os.environ.get("PARASTOCK_DEV_PASSWORD") if admin else None) \
                    or secrets.token_urlsafe(9)
                user = User.objects.create_user(username, password=password, first_name=first_name,
                                                is_superuser=admin, is_staff=admin)
                self.stdout.write(f"Compte « {username} » ({'admin' if admin else 'vendeuse'}) créé. "
                                  f"Mot de passe : {password}  (notez-le, il ne sera plus affiché)")
            accounts[username] = user

        if reset:
            self.wipe()
        CompanySettings.load()

        cats = [Category.objects.get_or_create(name=n, defaults={"color": c})[0] for n, c in CATEGORIES]
        supplier, _ = Supplier.objects.get_or_create(name=SUPPLIER["name"], defaults=SUPPLIER)
        for partner in PARTNERS:
            PartnerParapharmacy.objects.get_or_create(name=partner["name"], defaults=partner)

        today = timezone.localdate()
        receipt_lines = []
        for name, brand, ci, barcode, buy, sell, lo, hi, qty, months in PRODUCTS:
            product, created = Product.objects.get_or_create(barcode=barcode, defaults={
                "name": name, "brand": brand, "category": cats[ci], "supplier": supplier,
                "purchase_price": Decimal(buy), "sale_price": Decimal(sell), "min_stock": lo, "max_stock": hi,
                "description": f"{name} — produit de démonstration.",
            })
            if not created:
                continue
            product.image.save("photo.webp", normalize_product_image(product_picture(name, brand, cats[ci].color)), save=True)
            receipt_lines.append(ReceiptLine(product=product, quantity=qty, lot_number=f"{barcode[-4:]}A",
                                             expiry_date=today + timedelta(days=30 * months)))

        if receipt_lines:
            receipt = Receipt.objects.create(number=next_number(Receipt, "BR"), supplier=supplier,
                                             created_by=accounts["pharmacien"], note="Stock de départ")
            for line in receipt_lines:
                line.receipt = receipt
            ReceiptLine.objects.bulk_create(receipt_lines)
            validate_receipt(receipt, accounts["pharmacien"])

        self.stdout.write(self.style.SUCCESS(
            f"{Product.objects.count()} produits, {PartnerParapharmacy.objects.count()} parapharmacies partenaires, "
            f"{Supplier.objects.count()} fournisseur(s), {StockMovement.objects.count()} mouvements."
        ))

    def wipe(self):
        # Ordre imposé par les clés protégées (PROTECT) : documents et mouvements d'abord.
        for model in (StockMovement, InvoiceLine, Invoice, Client, ReceiptLine, Receipt, LoanLine, Loan,
                      PartnerParapharmacy, Lot, PriceHistory, Product, Category, Supplier):
            model.objects.all().delete()
        AuditLog.objects.create(action=AuditLog.SETTINGS_CHANGED, label="Données réinitialisées (seed --reset)")
        self.stdout.write("Données métier effacées (comptes, paramètres et journal conservés).")
