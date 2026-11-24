import uuid
from decimal import Decimal

from django.core.validators import FileExtensionValidator

from django.db import models
from django.db.models import Sum
from django.utils import timezone


def product_image_path(instance, filename):
    # Nom aléatoire : on ne garde jamais le nom de fichier envoyé.
    ext = filename.rsplit(".", 1)[-1].lower()
    return f"products/{uuid.uuid4().hex}.{ext}"


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    color = models.CharField(max_length=9, default="#1F7A4D")

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Supplier(models.Model):
    name = models.CharField(max_length=120, unique=True)
    contact_name = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    city = models.CharField(max_length=80, blank=True)
    lead_time_days = models.PositiveIntegerField(default=3)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    name = models.CharField(max_length=160)
    brand = models.CharField(max_length=80, blank=True)
    barcode = models.CharField(max_length=32, unique=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    supplier = models.ForeignKey(
        Supplier, on_delete=models.SET_NULL, null=True, blank=True, related_name="products"
    )
    purchase_price = models.DecimalField(max_digits=10, decimal_places=3, default=Decimal("0"))
    sale_price = models.DecimalField(max_digits=10, decimal_places=3, default=Decimal("0"))
    min_stock = models.PositiveIntegerField(default=5)
    max_stock = models.PositiveIntegerField(default=40)
    location = models.CharField(max_length=40, blank=True, help_text="Rayon / étagère")
    image = models.ImageField(
        upload_to=product_image_path, blank=True,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.brand} {self.name}".strip()

    @property
    def quantity(self):
        annotated = getattr(self, "qty_total", None)
        if annotated is not None:
            return annotated
        return self.lots.aggregate(total=Sum("quantity"))["total"] or 0

    @property
    def status(self):
        qty = self.quantity
        if qty == 0:
            return "out"
        if qty <= self.min_stock:
            return "low"
        return "ok"


class Lot(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="lots")
    lot_number = models.CharField(max_length=40)
    expiry_date = models.DateField()
    quantity = models.PositiveIntegerField(default=0)
    received_at = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["expiry_date"]
        unique_together = ("product", "lot_number")

    def __str__(self):
        return f"{self.product} · lot {self.lot_number}"

    @property
    def days_left(self):
        return (self.expiry_date - timezone.localdate()).days


class StockMovement(models.Model):
    IN = "in"
    OUT = "out"
    ADJUST = "adjust"
    TYPES = [(IN, "Entrée"), (OUT, "Sortie"), (ADJUST, "Ajustement")]

    REASONS = [
        ("purchase", "Réception fournisseur"),
        ("sale", "Vente"),
        ("return", "Retour client"),
        ("expired", "Produit périmé"),
        ("damaged", "Casse / abîmé"),
        ("inventory", "Inventaire"),
    ]

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="movements")
    lot = models.ForeignKey(Lot, on_delete=models.SET_NULL, null=True, blank=True, related_name="movements")
    type = models.CharField(max_length=10, choices=TYPES)
    reason = models.CharField(max_length=20, choices=REASONS)
    quantity = models.IntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=3, default=Decimal("0"))
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    invoice = models.ForeignKey(
        "Invoice", on_delete=models.SET_NULL, null=True, blank=True, related_name="movements"
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_type_display()} {self.quantity} × {self.product}"


class Invoice(models.Model):
    """Facture client (prix TTC). Chaque ligne sort le stock par des mouvements « Vente »."""

    number = models.CharField(max_length=20, unique=True, editable=False)
    customer_name = models.CharField(max_length=120, blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.number

    @property
    def total(self):
        return sum((line.total for line in self.lines.all()), Decimal("0"))


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="invoice_lines")
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=3)

    class Meta:
        ordering = ["id"]

    @property
    def total(self):
        return self.unit_price * self.quantity
