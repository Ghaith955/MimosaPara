from datetime import datetime, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from .invoices import InvoiceCreateSerializer, InvoiceSerializer, cancel_invoice, create_invoice
from .models import Category, Invoice, Lot, Product, StockMovement, Supplier
from .images import normalize_product_image
from .serializers import (
    CategorySerializer,
    ProductImageSerializer,
    LotSerializer,
    ProductSerializer,
    StockMovementSerializer,
    SupplierSerializer,
)

MONTHS_FR = ["Janv", "Févr", "Mars", "Avr", "Mai", "Juin", "Juil", "Août", "Sept", "Oct", "Nov", "Déc"]


def int_param(value, name, lo, hi):
    """Entier lu dans l'adresse : 400 clair au lieu d'une erreur 500."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValidationError({name: "Nombre entier attendu."})
    if not lo <= n <= hi:
        raise ValidationError({name: f"Valeur entre {lo} et {hi} attendue."})
    return n


def products_with_qty():
    return (
        Product.objects.select_related("category", "supplier")
        .prefetch_related("lots")
        .annotate(qty_total=Coalesce(Sum("lots__quantity"), 0))
    )


class CategoryViewSet(viewsets.ModelViewSet):
    serializer_class = CategorySerializer
    queryset = Category.objects.annotate(product_count=Count("products"))


class SupplierViewSet(viewsets.ModelViewSet):
    serializer_class = SupplierSerializer
    queryset = Supplier.objects.annotate(product_count=Count("products"))


class ProductViewSet(viewsets.ModelViewSet):
    serializer_class = ProductSerializer

    def get_queryset(self):
        qs = products_with_qty()
        p = self.request.query_params
        if q := p.get("q"):
            qs = qs.filter(Q(name__icontains=q) | Q(brand__icontains=q) | Q(barcode__icontains=q))
        if cat := p.get("category"):
            qs = qs.filter(category_id=cat)
        if sup := p.get("supplier"):
            qs = qs.filter(supplier_id=sup)
        st = p.get("status")
        if st == "out":
            qs = qs.filter(qty_total=0)
        elif st == "low":
            qs = qs.filter(qty_total__gt=0, qty_total__lte=F("min_stock"))
        elif st == "ok":
            qs = qs.filter(qty_total__gt=F("min_stock"))
        return qs

    @action(detail=True, methods=["post", "delete"], parser_classes=[MultiPartParser])
    def image(self, request, pk=None):
        product = self.get_object()
        if request.method == "DELETE":
            product.image.delete(save=True)
            return Response(status=status.HTTP_204_NO_CONTENT)
        ser = ProductImageSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        old = product.image.name
        product.image.save("photo.webp", normalize_product_image(ser.validated_data["image"]), save=True)
        if old:
            product.image.storage.delete(old)
        return Response({"image": product.image.url})

    def destroy(self, request, *args, **kwargs):
        product = self.get_object()
        if product.movements.exists():
            # On garde l'historique : archivage plutôt que suppression.
            product.is_active = False
            product.save(update_fields=["is_active"])
            return Response({"archived": True}, status=status.HTTP_200_OK)
        return super().destroy(request, *args, **kwargs)


class LotViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = LotSerializer

    def get_queryset(self):
        qs = Lot.objects.select_related("product").filter(quantity__gt=0)
        if days := self.request.query_params.get("within"):
            days = int_param(days, "within", 0, 3650)
            qs = qs.filter(expiry_date__lte=timezone.localdate() + timedelta(days=days))
        return qs


class MovementViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = StockMovementSerializer

    def get_queryset(self):
        qs = StockMovement.objects.select_related("product", "lot")
        p = self.request.query_params
        if t := p.get("type"):
            qs = qs.filter(type=t)
        if prod := p.get("product"):
            qs = qs.filter(product_id=prod)
        if q := p.get("q"):
            qs = qs.filter(Q(product__name__icontains=q) | Q(product__brand__icontains=q))
        return qs[: int_param(p.get("limit", 200), "limit", 1, 1000)]

    def create(self, request, *args, **kwargs):
        # Une vente peut toucher plusieurs lots (FEFO) : on renvoie toutes les lignes créées.
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(self.get_serializer(ser.created, many=True).data, status=status.HTTP_201_CREATED)


class InvoiceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Factures : création et annulation seulement, une facture émise ne se modifie pas."""

    serializer_class = InvoiceSerializer

    def get_queryset(self):
        qs = Invoice.objects.prefetch_related("lines__product")
        p = self.request.query_params
        if q := p.get("q"):
            qs = qs.filter(Q(number__icontains=q) | Q(customer_name__icontains=q))
        return qs[: int_param(p.get("limit", 200), "limit", 1, 1000)] if self.action == "list" else qs

    def create(self, request):
        ser = InvoiceCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        invoice = create_invoice(ser.validated_data)
        return Response(InvoiceSerializer(self.get_queryset().get(pk=invoice.pk)).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        cancel_invoice(self.get_object())
        return Response(InvoiceSerializer(self.get_queryset().get(pk=pk)).data)


def _month_starts(n):
    today = timezone.localdate().replace(day=1)
    months = []
    y, m = today.year, today.month
    for _ in range(n):
        months.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(months))


@api_view(["GET"])
def dashboard(request):
    today = timezone.localdate()
    products = list(products_with_qty().filter(is_active=True))
    total = len(products)
    out = [p for p in products if p.qty_total == 0]
    low = [p for p in products if 0 < p.qty_total <= p.min_stock]
    healthy = total - len(out) - len(low)

    stock_value = sum((p.purchase_price * p.qty_total for p in products), Decimal("0"))
    retail_value = sum((p.sale_price * p.qty_total for p in products), Decimal("0"))
    units = sum(p.qty_total for p in products)

    lots = Lot.objects.select_related("product").filter(quantity__gt=0)
    soon = lots.filter(expiry_date__lte=today + timedelta(days=90))
    expired = lots.filter(expiry_date__lt=today)
    at_risk_value = sum((l.quantity * l.product.purchase_price for l in soon), Decimal("0"))

    # Une facture annulée ne compte ni en vente ni en retour.
    valid_moves = StockMovement.objects.exclude(invoice__cancelled_at__isnull=False)

    # Mouvements mensuels (6 derniers mois)
    months = _month_starts(6)
    start = timezone.make_aware(datetime(months[0][0], months[0][1], 1))
    money = ExpressionWrapper(F("quantity") * F("unit_price"), output_field=DecimalField(max_digits=14, decimal_places=3))
    rows = (
        valid_moves.filter(created_at__gte=start)
        .annotate(month=TruncMonth("created_at"))
        .values("month", "type")
        .annotate(qty=Sum("quantity"), amount=Coalesce(Sum(money), Value(Decimal("0")), output_field=DecimalField()))
    )
    by_month = {(y, m): {"in": 0, "out": 0, "revenue": 0.0} for y, m in months}
    for r in rows:
        key = (r["month"].year, r["month"].month)
        if key in by_month and r["type"] in ("in", "out"):
            by_month[key][r["type"]] += r["qty"]
            if r["type"] == "out":
                by_month[key]["revenue"] += float(r["amount"])
    monthly = [
        {"label": MONTHS_FR[m - 1], "year": y, "partial": (y, m) == months[-1], **by_month[(y, m)]}
        for y, m in months
    ]

    # Rotation : unités vendues sur 30 jours
    last30 = timezone.now() - timedelta(days=30)
    top = (
        valid_moves.filter(type="out", reason="sale", created_at__gte=last30)
        .values("product_id", "product__name", "product__brand", "product__category__color")
        .annotate(units=Sum("quantity"), revenue=Sum(money))
        .order_by("-units")[:5]
    )

    categories = []
    for c in Category.objects.all():
        items = [p for p in products if p.category_id == c.id]
        categories.append({
            "id": c.id,
            "name": c.name,
            "color": c.color,
            "products": len(items),
            "units": sum(p.qty_total for p in items),
            "value": float(sum((p.purchase_price * p.qty_total for p in items), Decimal("0"))),
        })
    categories.sort(key=lambda c: -c["value"])

    # Liste d'attention : ruptures, stocks bas, lots à surveiller
    attention = []
    for p in out:
        attention.append({"product_id": p.id, "name": p.name, "brand": p.brand, "image": p.image.url if p.image else None, "issue": "Rupture de stock",
                          "detail": f"0 / min {p.min_stock}", "priority": "high", "color": p.category.color})
    for p in sorted(low, key=lambda p: p.qty_total / max(p.min_stock, 1)):
        attention.append({"product_id": p.id, "name": p.name, "brand": p.brand, "image": p.image.url if p.image else None, "issue": "Stock bas",
                          "detail": f"{p.qty_total} / min {p.min_stock}", "priority": "medium", "color": p.category.color})
    for l in soon.order_by("expiry_date")[:6]:
        d = (l.expiry_date - today).days
        attention.append({"product_id": l.product_id, "name": l.product.name, "brand": l.product.brand,
                          "image": l.product.image.url if l.product.image else None,
                          "issue": "Lot périmé" if d < 0 else f"Expire dans {d} j",
                          "detail": f"Lot {l.lot_number} · {l.quantity} u.",
                          "priority": "high" if d < 30 else "medium", "color": l.product.category.color})

    reorder = [
        {"product_id": p.id, "name": p.name, "brand": p.brand, "quantity": p.qty_total,
         "suggested": max(p.max_stock - p.qty_total, 0),
         "supplier": p.supplier.name if p.supplier else None,
         "cost": float(p.purchase_price * max(p.max_stock - p.qty_total, 0))}
        for p in out + low
    ][:8]

    def sales_between(a, b):
        agg = valid_moves.filter(type="out", reason="sale", created_at__gte=a, created_at__lt=b).aggregate(
            v=Coalesce(Sum(money), Value(Decimal("0")), output_field=DecimalField()), u=Coalesce(Sum("quantity"), 0))
        return float(agg["v"]), agg["u"]

    now = timezone.now()
    cur, cur_units = sales_between(now - timedelta(days=30), now)
    prev, _ = sales_between(now - timedelta(days=60), now - timedelta(days=30))
    return Response({
        "generated_at": timezone.now(),
        "kpis": {
            "products": total,
            "units": units,
            "healthy": healthy,
            "low": len(low),
            "out": len(out),
            "availability": round(100 * (total - len(out)) / total, 1) if total else 0,
            "stock_value": float(stock_value),
            "retail_value": float(retail_value),
            "expiring_lots": soon.count(),
            "expired_lots": expired.count(),
            "at_risk_value": float(at_risk_value),
        },
        "stock_health": [
            {"key": "ok", "count": healthy},
            {"key": "low", "count": len(low)},
            {"key": "out", "count": len(out)},
        ],
        "monthly": monthly,
        "revenue_trend": {"current": cur, "previous": prev, "units": cur_units,
                          "change": round(100 * (cur - prev) / prev, 1) if prev else None},
        "top_products": [
            {"id": t["product_id"], "name": t["product__name"], "brand": t["product__brand"],
             "color": t["product__category__color"], "units": t["units"], "revenue": float(t["revenue"] or 0)}
            for t in top
        ],
        "categories": categories,
        "attention": attention[:10],
        "reorder": reorder,
    })
