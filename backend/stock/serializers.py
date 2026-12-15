from django.db import models, transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from .audit import record
from .models import AuditLog, Category, Lot, PriceHistory, Product, StockMovement, Supplier
from .permissions import is_admin
from .pricing import sale_price_for

MARGE_ERROR = "La marge de vente doit être un nombre entre 0 et 200 %."
MARGE_RANGE_ERROR = MARGE_ERROR.replace("%", "%%")  # min_value/max_value passent par un « % » de formatage de DRF

CATEGORY_COLORS = ["#1F7A4D", "#E0A526", "#3E7CB1", "#D78BA6", "#8A6BBE", "#C8673B", "#4BA3A0", "#7A8B3C", "#B8545B"]


class CategorySerializer(serializers.ModelSerializer):
    """Catégories : l'administrateur et la vendeuse en ajoutent et les renomment (journal d'audit)."""

    product_count = serializers.IntegerField(read_only=True, default=0)
    color = serializers.RegexField(r"^#[0-9A-Fa-f]{6}$", required=False,
                                   error_messages={"invalid": "Couleur invalide (ex. #1F7A4D)."})

    class Meta:
        model = Category
        fields = ["id", "name", "color", "product_count"]
        extra_kwargs = {"name": {"validators": [], "error_messages": {
            "blank": "Donnez un nom à la catégorie.", "max_length": "80 caractères au maximum."}}}

    def validate_name(self, value):
        name = " ".join(value.split())
        if not name:
            raise serializers.ValidationError("Donnez un nom à la catégorie.")
        same = Category.objects.filter(name__iexact=name)
        if self.instance:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError(f"La catégorie « {same.first().name} » existe déjà.")
        return name

    def create(self, validated_data):
        validated_data.setdefault("color", CATEGORY_COLORS[Category.objects.count() % len(CATEGORY_COLORS)])
        category = super().create(validated_data)
        record(self.context["request"].user, AuditLog.CATEGORY_CHANGED, category, {"name": [None, category.name]})
        return category

    def update(self, instance, validated_data):
        old = instance.name
        category = super().update(instance, validated_data)
        if category.name != old:
            record(self.context["request"].user, AuditLog.CATEGORY_CHANGED, category, {"name": [old, category.name]})
        return category


class SupplierSerializer(serializers.ModelSerializer):
    product_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Supplier
        fields = ["id", "code", "name", "contact_name", "phone", "email", "city", "lead_time_days", "product_count"]

    def validate_code(self, code):
        code = code.strip().upper()
        if code:
            taken = Supplier.objects.filter(code__iexact=code)
            if self.instance is not None:
                taken = taken.exclude(pk=self.instance.pk)
            if taken.exists():
                raise serializers.ValidationError(f"Le code {code} est déjà utilisé par un autre fournisseur.")
        return code


class LotSerializer(serializers.ModelSerializer):
    days_left = serializers.IntegerField(read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_brand = serializers.CharField(source="product.brand", read_only=True)
    product_image = serializers.SerializerMethodField()

    def get_product_image(self, obj):
        return obj.product.image.url if obj.product.image else None

    class Meta:
        model = Lot
        fields = [
            "id", "product", "product_name", "product_brand", "product_image", "lot_number",
            "expiry_date", "quantity", "received_at", "days_left",
        ]


class ProductSerializer(serializers.ModelSerializer):
    purchase_price = serializers.DecimalField(
        max_digits=10, decimal_places=3, min_value=0, required=False,
        error_messages={"min_value": "Le prix ne peut pas être négatif."},
    )
    sale_price = serializers.DecimalField(
        max_digits=10, decimal_places=3, min_value=0, required=False,
        error_messages={"min_value": "Le prix ne peut pas être négatif."},
    )
    # Taux libre (0 à 100 %, 2 décimales), modifiable par l'administrateur et la vendeuse ; chaque
    # changement est gardé dans l'historique du produit. Une facture garde le taux du jour de la vente.
    tva_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False,
        error_messages={"min_value": "Le taux de TVA ne peut pas être négatif.",
                        "max_value": "Le taux de TVA ne peut pas dépasser 100 %%.",
                        "max_decimal_places": "Deux chiffres après la virgule au maximum (ex. 5,5 ou 18,75).",
                        "invalid": "Taux de TVA invalide : un nombre comme 19 ou 5,5."},
    )
    # Marge de vente (en % du prix d'achat) saisie dans la fiche : elle fixe le prix de vente si celui-ci n'est pas
    # envoyé. Réglable à chaque produit, jamais mémorisée ; seul le prix de vente est stocké.
    marge_vente = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=200, required=False, write_only=True,
        error_messages={"min_value": MARGE_RANGE_ERROR, "max_value": MARGE_RANGE_ERROR, "invalid": MARGE_ERROR,
                        "null": MARGE_ERROR, "max_digits": MARGE_ERROR, "max_whole_digits": MARGE_ERROR,
                        "max_decimal_places": "Deux chiffres après la virgule au maximum (ex. 32,5)."},
    )
    quantity = serializers.IntegerField(read_only=True)
    status = serializers.CharField(read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    category_color = serializers.CharField(source="category.color", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True, default=None)
    next_expiry = serializers.SerializerMethodField()
    image = serializers.SerializerMethodField()
    lots = LotSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = [
            "id", "name", "brand", "description", "barcode", "category", "category_name", "category_color",
            "supplier", "supplier_name", "purchase_price", "marge_vente", "sale_price", "tva_rate", "min_stock", "max_stock",
            "location", "image", "is_active", "quantity", "status", "next_expiry", "lots", "created_at",
        ]

    def get_image(self, obj):
        return obj.image.url if obj.image else None

    def get_next_expiry(self, obj):
        lot = next((l for l in obj.lots.all() if l.quantity > 0), None)
        return lot.expiry_date if lot else None

    # Champs que seule l'admin peut changer : taux de TVA (montants des factures) et archivage.
    ADMIN_FIELDS = {"is_active": "L'archivage"}

    def validate(self, attrs):
        lo = attrs.get("min_stock", getattr(self.instance, "min_stock", 0))
        hi = attrs.get("max_stock", getattr(self.instance, "max_stock", 0))
        if hi and lo > hi:
            raise serializers.ValidationError({"max_stock": "Le stock maximum doit être supérieur au stock minimum."})
        # Marge saisie sans prix de vente : le prix se calcule (prix d'achat × (1 + marge/100)). Aucune marge n'est
        # mémorisée : elle se choisit à chaque produit, le prix de vente envoyé reste prioritaire.
        marge = attrs.pop("marge_vente", None)
        buy = attrs.get("purchase_price", getattr(self.instance, "purchase_price", None))
        if marge is not None and buy and "sale_price" not in attrs:
            attrs["sale_price"] = sale_price_for(buy, marge)
        request = self.context.get("request")
        if request and not is_admin(request.user):
            for field, label in self.ADMIN_FIELDS.items():
                current = getattr(self.instance, field) if self.instance else Product._meta.get_field(field).default
                if field in attrs and attrs[field] != current:
                    raise PermissionDenied(f"{label} ne peut être modifié que par l'administrateur.")
        return attrs

    @transaction.atomic
    def update(self, instance, validated_data):
        before = {f: getattr(instance, f) for f, _ in PriceHistory.FIELDS}
        product = super().update(instance, validated_data)
        user = self.context["request"].user if self.context.get("request") else None
        changes = {}
        for field, _ in PriceHistory.FIELDS:
            new = getattr(product, field)
            if new != before[field]:
                PriceHistory.objects.create(product=product, field=field, old_price=before[field], new_price=new, user=user)
                changes[field] = [before[field], new]
        if changes:
            record(user, AuditLog.PRICE_CHANGE, product, changes)
        return product


class PriceHistorySerializer(serializers.ModelSerializer):
    field_label = serializers.CharField(source="get_field_display", read_only=True)
    user_name = serializers.SerializerMethodField()

    class Meta:
        model = PriceHistory
        fields = ["id", "field", "field_label", "old_price", "new_price", "user_name", "changed_at"]

    def get_user_name(self, obj):
        return (obj.user.get_full_name() or obj.user.username) if obj.user else "—"


class StockMovementSerializer(serializers.ModelSerializer):
    """Lecture du registre : quantité signée (+ entrée, − sortie), qui, avec qui, quel document."""

    product_name = serializers.CharField(source="product.name", read_only=True)
    product_brand = serializers.CharField(source="product.brand", read_only=True)
    product_barcode = serializers.CharField(source="product.barcode", read_only=True)
    lot_label = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    type_label = serializers.CharField(source="get_type_display", read_only=True)
    reason_label = serializers.CharField(source="get_reason_display", read_only=True)
    quantity = serializers.IntegerField(source="signed_quantity", read_only=True)
    direction = serializers.CharField(read_only=True)
    partner_name = serializers.CharField(source="partner.name", read_only=True, default=None)
    user_name = serializers.SerializerMethodField()
    document = serializers.SerializerMethodField()

    class Meta:
        model = StockMovement
        fields = [
            "id", "product", "product_name", "product_brand", "product_barcode", "lot", "lot_label",
            "type", "type_label", "direction", "reason", "reason_label", "quantity", "unit_price", "note",
            "created_at", "partner", "partner_name", "user_name", "document",
        ]

    def get_user_name(self, obj):
        return (obj.user.get_full_name() or obj.user.username) if obj.user else None

    def get_document(self, obj):
        for kind, doc in (("invoice", obj.invoice), ("receipt", obj.receipt), ("loan", obj.loan)):
            if doc is not None:
                return {"kind": kind, "id": doc.id, "number": doc.number}
        return None


class AdjustmentSerializer(serializers.Serializer):
    """Ajustement de stock (admin) : quantité signée, motif obligatoire."""

    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.IntegerField(error_messages={"invalid": "Nombre entier attendu."})
    lot = serializers.PrimaryKeyRelatedField(queryset=Lot.objects.all(), required=False, allow_null=True)
    reason = serializers.ChoiceField(
        choices=StockMovement.REASONS,
        error_messages={"invalid_choice": "Choisissez un motif.", "required": "Le motif est obligatoire."},
    )
    note = serializers.CharField(max_length=200, required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs["quantity"] == 0:
            raise serializers.ValidationError({"quantity": "La quantité ne peut pas être nulle."})
        lot = attrs.get("lot")
        if lot and lot.product_id != attrs["product"].id:
            raise serializers.ValidationError({"lot": "Ce lot n'appartient pas à ce produit."})
        if attrs["reason"] == "other" and not attrs.get("note", "").strip():
            raise serializers.ValidationError({"note": "Précisez le motif de l'ajustement."})
        return attrs

    @transaction.atomic
    def create(self, data):
        from .inventory import put, take

        product, qty, lot = data["product"], data["quantity"], data.get("lot")
        user = self.context["request"].user
        common = {"type": StockMovement.ADJUSTMENT, "user": user, "reason": data["reason"], "note": data.get("note", "")}
        before = product.lots.aggregate(total=models.Sum("quantity"))["total"] or 0
        if qty > 0:
            lot = lot or product.lots.order_by("-expiry_date", "-id").first()
            if lot is None:
                raise serializers.ValidationError({"lot": "Ce produit n'a aucun lot : faites entrer le stock par un bon de réception."})
            movements = [put(product, qty, lot=lot, **common)]
        else:
            # Sortie : FEFO, lots périmés compris (on retire justement les boîtes périmées ou cassées).
            movements = take(product, -qty, lots=[lot] if lot else None, include_expired=True, **common)
        record(user, AuditLog.ADJUSTMENT, product, {
            "stock": [before, before + qty], "reason": dict(StockMovement.REASONS)[data["reason"]],
            **({"note": data["note"]} if data.get("note") else {}),
        })
        return movements


class ProductImageSerializer(serializers.Serializer):
    MAX_BYTES = 5 * 1024 * 1024
    image = serializers.ImageField()

    def validate_image(self, f):
        if f.size > self.MAX_BYTES:
            raise serializers.ValidationError("Image trop lourde : 5 Mo maximum.")
        if f.content_type not in ("image/jpeg", "image/png", "image/webp"):
            raise serializers.ValidationError("Format accepté : JPG, PNG ou WebP.")
        return f
