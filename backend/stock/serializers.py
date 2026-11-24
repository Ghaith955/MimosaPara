from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import Category, Lot, Product, StockMovement, Supplier


def out_lots(product, sale):
    """Lots à sortir en FEFO. Une vente ne prend jamais un lot périmé."""
    qs = product.lots.filter(quantity__gt=0).order_by("expiry_date")
    return qs.filter(expiry_date__gte=timezone.localdate()) if sale else qs


class CategorySerializer(serializers.ModelSerializer):
    product_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Category
        fields = ["id", "name", "color", "product_count"]


class SupplierSerializer(serializers.ModelSerializer):
    product_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Supplier
        fields = ["id", "name", "contact_name", "phone", "email", "city", "lead_time_days", "product_count"]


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
            "id", "name", "brand", "barcode", "category", "category_name", "category_color",
            "supplier", "supplier_name", "purchase_price", "sale_price", "min_stock", "max_stock",
            "location", "image", "is_active", "quantity", "status", "next_expiry", "lots", "created_at",
        ]

    def get_image(self, obj):
        return obj.image.url if obj.image else None

    def get_next_expiry(self, obj):
        lot = next((l for l in obj.lots.all() if l.quantity > 0), None)
        return lot.expiry_date if lot else None

    def validate(self, attrs):
        lo = attrs.get("min_stock", getattr(self.instance, "min_stock", 0))
        hi = attrs.get("max_stock", getattr(self.instance, "max_stock", 0))
        if hi and lo > hi:
            raise serializers.ValidationError({"max_stock": "Le stock maximum doit être supérieur au stock minimum."})
        return attrs


class StockMovementSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_brand = serializers.CharField(source="product.brand", read_only=True)
    lot_number = serializers.CharField(required=False, allow_blank=True, write_only=True)
    expiry_date = serializers.DateField(required=False, write_only=True)
    lot_label = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    type_label = serializers.CharField(source="get_type_display", read_only=True)
    reason_label = serializers.CharField(source="get_reason_display", read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id", "product", "product_name", "product_brand", "lot", "lot_label", "lot_number",
            "expiry_date", "type", "type_label", "reason", "reason_label", "quantity",
            "unit_price", "note", "created_at",
        ]
        read_only_fields = ["created_at"]

    def validate(self, attrs):
        mtype = attrs["type"]
        qty = attrs["quantity"]
        if mtype != StockMovement.ADJUST and qty <= 0:
            raise serializers.ValidationError({"quantity": "La quantité doit être positive."})
        if mtype == StockMovement.IN and not attrs.get("lot") and not attrs.get("lot_number"):
            raise serializers.ValidationError({"lot_number": "Indiquez le numéro de lot reçu."})
        if mtype == StockMovement.IN and not attrs.get("lot") and not attrs.get("expiry_date"):
            raise serializers.ValidationError({"expiry_date": "Indiquez la date de péremption du lot."})
        lot = attrs.get("lot")
        if lot and lot.product_id != attrs["product"].id:
            raise serializers.ValidationError({"lot": "Ce lot n'appartient pas à ce produit."})
        if mtype == StockMovement.OUT:
            is_sale = attrs.get("reason") == "sale"
            if lot and is_sale and lot.expiry_date < timezone.localdate():
                raise serializers.ValidationError({"lot": "Lot périmé : la vente est impossible."})
            if lot:
                available = lot.quantity
            else:
                available = sum(l.quantity for l in out_lots(attrs["product"], is_sale))
            if qty > available:
                raise serializers.ValidationError(
                    {"quantity": f"Stock insuffisant : {available} unité(s) disponible(s)."}
                )
        return attrs

    @transaction.atomic
    def create(self, data):
        product = data["product"]
        lot_number = data.pop("lot_number", "")
        expiry = data.pop("expiry_date", None)
        mtype, qty = data["type"], data["quantity"]

        # Chaque lot touché est relu verrouillé dans la transaction : deux saisies
        # simultanées ne peuvent pas partir d'une même quantité périmée (PostgreSQL).
        locked = lambda lot: Lot.objects.select_for_update().get(pk=lot.pk)
        self.created = []

        if mtype == StockMovement.IN:
            lot = data.get("lot")
            if lot is None:
                lot, _ = Lot.objects.get_or_create(
                    product=product, lot_number=lot_number, defaults={"expiry_date": expiry}
                )
            lot = locked(lot)
            lot.quantity += qty
            lot.save()
            data["lot"] = lot
            return self._record(data)

        if mtype == StockMovement.ADJUST:
            lot = data.get("lot") or product.lots.order_by("expiry_date").first()
            if lot is None:
                raise serializers.ValidationError({"lot": "Aucun lot à ajuster pour ce produit."})
            lot = locked(lot)
            before = lot.quantity
            lot.quantity = max(0, before + qty)
            lot.save()
            data["lot"] = lot
            # On enregistre l'écart réellement appliqué (un lot ne descend jamais sous 0).
            data["quantity"] = lot.quantity - before
            return self._record(data)

        # Sortie : FEFO (premier périmé, premier sorti) sauf si un lot est imposé.
        lots = [locked(data["lot"])] if data.get("lot") else out_lots(product, data.get("reason") == "sale").select_for_update()
        remaining = qty
        for lot in lots:
            take = min(lot.quantity, remaining)
            lot.quantity -= take
            lot.save()
            self._record({**data, "lot": lot, "quantity": take})
            remaining -= take
            if remaining == 0:
                break
        if remaining:
            # Le stock a changé entre la vérification et l'écriture : on annule tout.
            raise serializers.ValidationError({"quantity": f"Stock insuffisant : {qty - remaining} unité(s) disponible(s)."})
        return self.created[0]

    def _record(self, data):
        mv = StockMovement.objects.create(**data)
        self.created.append(mv)
        return mv


class ProductImageSerializer(serializers.Serializer):
    MAX_BYTES = 5 * 1024 * 1024
    image = serializers.ImageField()

    def validate_image(self, f):
        if f.size > self.MAX_BYTES:
            raise serializers.ValidationError("Image trop lourde : 5 Mo maximum.")
        if f.content_type not in ("image/jpeg", "image/png", "image/webp"):
            raise serializers.ValidationError("Format accepté : JPG, PNG ou WebP.")
        return f
