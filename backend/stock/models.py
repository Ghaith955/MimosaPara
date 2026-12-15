import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator

from django.db import models
from django.db.models import Sum
from django.utils import timezone


class CompanySettings(models.Model):
    """Coordonnées de la société imprimées sur les factures. Une seule ligne (pk=1), modifiable par l'admin."""

    name = models.CharField(max_length=120, default="Mimosa Para")
    address = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    matricule_fiscal = models.CharField(max_length=13, blank=True)  # normalisé : 0000120HPM000
    loan_alert_days = models.PositiveIntegerField(default=15)
    # Factures : sans TVA, seuls les prix et le total TTC apparaissent (ni HT, ni TVA, ni dans le QR code).
    show_tva = models.BooleanField(default=False)
    # Timbre fiscal ajouté à chaque facture fournisseur (montant fixé par la loi de finances, modifiable ici).
    timbre_fiscal = models.DecimalField(max_digits=6, decimal_places=3, default=Decimal("1.000"))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "paramètres de la société"
        verbose_name_plural = "paramètres de la société"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]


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
    code = models.CharField(max_length=12, blank=True)  # code court (ex. CNP) : se tape à la saisie d'une réception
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
    description = models.TextField(blank=True)
    barcode = models.CharField(max_length=32, unique=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    supplier = models.ForeignKey(
        Supplier, on_delete=models.SET_NULL, null=True, blank=True, related_name="products"
    )
    purchase_price = models.DecimalField(max_digits=10, decimal_places=3, default=Decimal("0"))
    sale_price = models.DecimalField(max_digits=10, decimal_places=3, default=Decimal("0"))  # TTC
    tva_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("19.00"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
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


class PriceHistory(models.Model):
    """Chaque changement de prix d'achat, de prix de vente ou de taux de TVA : ancien, nouveau, qui, quand."""

    PURCHASE = "purchase_price"
    SALE = "sale_price"
    TVA = "tva_rate"
    FIELDS = [(PURCHASE, "Prix d'achat"), (SALE, "Prix de vente"), (TVA, "Taux de TVA")]

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="price_history")
    field = models.CharField(max_length=20, choices=FIELDS)
    old_price = models.DecimalField(max_digits=10, decimal_places=3)
    new_price = models.DecimalField(max_digits=10, decimal_places=3)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-changed_at", "-id"]
        verbose_name_plural = "price history"

    def __str__(self):
        return f"{self.product} · {self.get_field_display()} {self.old_price} → {self.new_price}"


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
    """Seule porte d'entrée et de sortie du stock : chaque variation d'un lot a son mouvement.

    `quantity` est positive pour tous les types, sauf ADJUSTMENT qui porte son signe (+/−).
    """

    SUPPLIER_DELIVERY = "SUPPLIER_DELIVERY"
    SALE = "SALE"
    SALE_RETURN = "SALE_RETURN"
    LOAN_OUT = "LOAN_OUT"
    LOAN_IN = "LOAN_IN"
    LOAN_RETURN_RECEIVED = "LOAN_RETURN_RECEIVED"
    LOAN_RETURN_SENT = "LOAN_RETURN_SENT"
    ADJUSTMENT = "ADJUSTMENT"
    TYPES = [
        (SUPPLIER_DELIVERY, "Réception fournisseur"),
        (SALE, "Vente"),
        (SALE_RETURN, "Annulation de vente"),
        (LOAN_OUT, "Prêt à une parapharmacie"),
        (LOAN_IN, "Emprunt à une parapharmacie"),
        (LOAN_RETURN_RECEIVED, "Retour de prêt reçu"),
        (LOAN_RETURN_SENT, "Retour d'emprunt rendu"),
        (ADJUSTMENT, "Ajustement"),
    ]
    INCOMING = {SUPPLIER_DELIVERY, SALE_RETURN, LOAN_IN, LOAN_RETURN_RECEIVED}
    OUTGOING = {SALE, LOAN_OUT, LOAN_RETURN_SENT}

    # Motif obligatoire des ajustements (admin)
    REASONS = [
        ("inventory", "Correction d'inventaire"),
        ("expired", "Produit périmé"),
        ("damaged", "Casse / abîmé"),
        ("customer_return", "Retour client"),
        ("other", "Autre (préciser)"),
    ]

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="movements")
    lot = models.ForeignKey(Lot, on_delete=models.SET_NULL, null=True, blank=True, related_name="movements")
    type = models.CharField(max_length=24, choices=TYPES)
    reason = models.CharField(max_length=20, choices=REASONS, blank=True)
    quantity = models.IntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=3, default=Decimal("0"))
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    partner = models.ForeignKey(
        "PartnerParapharmacy", on_delete=models.PROTECT, null=True, blank=True, related_name="movements"
    )
    # Document à l'origine du mouvement (un seul est renseigné, aucun pour un ajustement)
    invoice = models.ForeignKey("Invoice", on_delete=models.SET_NULL, null=True, blank=True, related_name="movements")
    receipt = models.ForeignKey("Receipt", on_delete=models.SET_NULL, null=True, blank=True, related_name="movements")
    loan = models.ForeignKey("Loan", on_delete=models.SET_NULL, null=True, blank=True, related_name="movements")

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["type", "created_at"])]

    def __str__(self):
        return f"{self.get_type_display()} {self.signed_quantity:+d} × {self.product}"

    @property
    def signed_quantity(self):
        if self.type == self.ADJUSTMENT:
            return self.quantity
        return -self.quantity if self.type in self.OUTGOING else self.quantity

    @property
    def direction(self):
        """« entree » si le stock augmente, « sortie » s'il diminue."""
        return "entree" if self.signed_quantity > 0 else "sortie"


class Client(models.Model):
    """Client de la parapharmacie. Numéro CLT-00001 attribué automatiquement, jamais réutilisé."""

    number = models.CharField(max_length=20, unique=True, null=True, editable=False)
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80, blank=True)
    matricule_fiscal = models.CharField(max_length=13, blank=True)  # clients professionnels
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["last_name", "first_name", "id"]

    def __str__(self):
        return f"{self.number} · {self.full_name}"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            # Basé sur la clé primaire : unique et croissant, même avec deux caisses en même temps.
            self.number = f"CLT-{self.pk:05d}"
            super().save(update_fields=["number"])


class Invoice(models.Model):
    """Facture client (prix TTC). Chaque ligne sort le stock par des mouvements « Vente »."""

    number = models.CharField(max_length=20, unique=True, editable=False)
    client = models.ForeignKey(Client, on_delete=models.PROTECT, null=True, blank=True, related_name="invoices")
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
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
    unit_price = models.DecimalField(max_digits=10, decimal_places=3)  # TTC
    tva_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("19.00"))  # copié du produit

    class Meta:
        ordering = ["id"]

    @property
    def total(self):
        return self.unit_price * self.quantity



class PartnerParapharmacy(models.Model):
    """Parapharmacie avec qui on se prête des produits."""

    name = models.CharField(max_length=120, unique=True)
    address = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    contact_name = models.CharField(max_length=120, blank=True)
    matricule_fiscal = models.CharField(max_length=13, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["name"]
        verbose_name = "parapharmacie partenaire"
        verbose_name_plural = "parapharmacies partenaires"

    def __str__(self):
        return self.name


class Receipt(models.Model):
    """Réception d'un document fournisseur : bon de livraison (BL) ou facture.

    Brouillon modifiable ; la validation fait entrer le stock. Une facture porte le timbre fiscal ;
    les BL se regroupent plus tard dans une facture fournisseur (SupplierInvoice).
    """

    DRAFT = "DRAFT"
    VALIDATED = "VALIDATED"
    STATUSES = [(DRAFT, "Brouillon"), (VALIDATED, "Validé")]
    BL = "BL"
    FACTURE = "FACTURE"
    DOC_TYPES = [(BL, "Bon de livraison"), (FACTURE, "Facture")]

    number = models.CharField(max_length=20, unique=True, editable=False)
    doc_type = models.CharField(max_length=10, choices=DOC_TYPES, default=BL)
    supplier_ref = models.CharField(max_length=40, blank=True)  # n° imprimé sur le BL ou la facture du fournisseur
    due_date = models.DateField(null=True, blank=True)
    paper_total = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)  # net à payer TTC du papier
    timbre = models.DecimalField(max_digits=6, decimal_places=3, default=Decimal("0"))  # facture seulement
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="receipts", null=True, blank=True)
    date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    validated_at = models.DateTimeField(null=True, blank=True)
    validated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # Facture fournisseur qui regroupe ce bon (admin) ; vide tant que le bon n'est pas facturé.
    supplier_invoice = models.ForeignKey("SupplierInvoice", on_delete=models.SET_NULL, null=True, blank=True, related_name="receipts")
    operator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.number


class ReceiptLine(models.Model):
    receipt = models.ForeignKey(Receipt, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="receipt_lines")
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)  # prix d'achat HT du papier
    discount = models.DecimalField(max_digits=5, decimal_places=2, default=0)  # remise % de la ligne
    tva_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    lot_number = models.CharField(max_length=40, blank=True)
    expiry_date = models.DateField()
    lot = models.ForeignKey(Lot, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")  # renseigné à la validation

    class Meta:
        ordering = ["id"]


class SupplierInvoice(models.Model):
    """Facture d'un fournisseur (admin) : regroupe des bons de réception validés et compare leur total
    (prix d'achat du jour de la réception) au total imprimé sur la facture papier."""

    number = models.CharField(max_length=40)  # numéro imprimé sur la facture du fournisseur
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="invoices")
    date = models.DateField(default=timezone.localdate)
    due_date = models.DateField(null=True, blank=True)
    paper_total = models.DecimalField(max_digits=12, decimal_places=3)  # net à payer TTC de la facture papier
    timbre = models.DecimalField(max_digits=6, decimal_places=3, default=Decimal("0"))
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["supplier", "number"], name="supplier_invoice_number_once")]

    def __str__(self):
        return f"{self.supplier} · {self.number}"


class Loan(models.Model):
    """Prêt (OUT : nous prêtons) ou emprunt (IN : nous empruntons) avec une parapharmacie partenaire.

    Le statut découle des retours : OPEN → PARTIALLY_RETURNED → CLOSED.
    """

    OUT = "OUT"
    IN = "IN"
    DIRECTIONS = [(OUT, "Prêt"), (IN, "Emprunt")]
    OPEN = "OPEN"
    PARTIAL = "PARTIALLY_RETURNED"
    CLOSED = "CLOSED"
    STATUSES = [(OPEN, "En cours"), (PARTIAL, "Rendu en partie"), (CLOSED, "Soldé")]

    number = models.CharField(max_length=20, unique=True, editable=False)
    direction = models.CharField(max_length=3, choices=DIRECTIONS)
    partner = models.ForeignKey(PartnerParapharmacy, on_delete=models.PROTECT, related_name="loans")
    date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=20, choices=STATUSES, default=OPEN)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.number

    def refresh_status(self):
        lines = list(self.lines.all())
        if all(line.quantity_returned >= line.quantity for line in lines):
            self.status, self.closed_at = self.CLOSED, self.closed_at or timezone.now()
        elif any(line.quantity_returned for line in lines):
            self.status, self.closed_at = self.PARTIAL, None
        else:
            self.status, self.closed_at = self.OPEN, None


class LoanLine(models.Model):
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="loan_lines")
    quantity = models.PositiveIntegerField()
    quantity_returned = models.PositiveIntegerField(default=0)
    # Emprunt seulement : lot et date des produits reçus du partenaire
    lot_number = models.CharField(max_length=40, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    lot = models.ForeignKey(Lot, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["loan", "product"], name="loan_product_once")]

    @property
    def pending(self):
        return self.quantity - self.quantity_returned


class AuditLog(models.Model):
    """Journal : qui a fait quoi, quand, avec l'ancienne et la nouvelle valeur."""

    PRICE_CHANGE = "price_change"
    RECEIPT_VALIDATED = "receipt_validated"
    LOAN_CREATED = "loan_created"
    LOAN_RETURN = "loan_return"
    ADJUSTMENT = "adjustment"
    USER_CREATED = "user_created"
    USER_CHANGED = "user_changed"
    SETTINGS_CHANGED = "settings_changed"
    INVOICE_CANCELLED = "invoice_cancelled"
    PRODUCT_ARCHIVED = "product_archived"
    CATEGORY_CHANGED = "category_changed"
    SUPPLIER_INVOICE = "supplier_invoice"
    INVOICE_CHANGED = "invoice_changed"
    ACTIONS = [
        (PRICE_CHANGE, "Changement de prix"),
        (RECEIPT_VALIDATED, "Réception validée"),
        (LOAN_CREATED, "Prêt ou emprunt"),
        (LOAN_RETURN, "Retour de prêt"),
        (ADJUSTMENT, "Ajustement de stock"),
        (USER_CREATED, "Compte créé"),
        (USER_CHANGED, "Compte modifié"),
        (SETTINGS_CHANGED, "Paramètres modifiés"),
        (INVOICE_CANCELLED, "Facture annulée"),
        (PRODUCT_ARCHIVED, "Produit archivé"),
        (CATEGORY_CHANGED, "Catégorie ajoutée ou modifiée"),
        (SUPPLIER_INVOICE, "Facture fournisseur"),
        (INVOICE_CHANGED, "Facture modifiée"),
    ]

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    action = models.CharField(max_length=32, choices=ACTIONS, db_index=True)
    object_type = models.CharField(max_length=40, blank=True)
    object_id = models.CharField(max_length=40, blank=True)
    label = models.CharField(max_length=200, blank=True)
    changes = models.JSONField(default=dict, blank=True)  # {"champ": [ancien, nouveau]}

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.created_at:%d/%m/%Y %H:%M} · {self.get_action_display()} · {self.label}"


class UserProfile(models.Model):
    """Réglages d'un compte. `must_change_password` : le mot de passe a été donné par quelqu'un d'autre
    (compte créé ou réinitialisé par l'admin, compte admin de départ) et doit être changé à la connexion."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    must_change_password = models.BooleanField(default=False)
    operator_code = models.CharField(max_length=10, blank=True)  # code opérateur tapé sur les réceptions

    def __str__(self):
        return f"Profil de {self.user}"

    @classmethod
    def of(cls, user):
        return cls.objects.get_or_create(user=user)[0]
