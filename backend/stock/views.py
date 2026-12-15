import csv
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .company import company_block
from .invoices import InvoiceCreateSerializer, InvoiceSerializer, InvoiceUpdateSerializer, cancel_invoice, create_invoice, update_invoice
from .models import AuditLog, Category, Invoice, Lot, PartnerParapharmacy, Product, StockMovement, Supplier
from .audit import record
from .images import normalize_product_image
from .permissions import IsAdmin, is_admin
from .serializers import (
    AdjustmentSerializer,
    CategorySerializer,
    ProductImageSerializer,
    LotSerializer,
    PriceHistorySerializer,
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
    """Ajout et renommage : admin et vendeuse. Suppression : admin, et seulement sans produit."""

    serializer_class = CategorySerializer
    queryset = Category.objects.annotate(product_count=Count("products"))

    def get_permissions(self):
        if self.action == "destroy":
            return [IsAuthenticated(), IsAdmin()]
        return [IsAuthenticated()]

    def destroy(self, request, *args, **kwargs):
        category = self.get_object()
        if category.product_count:
            return Response({"detail": f"« {category.name} » contient {category.product_count} produit(s) : "
                                       "changez-les de catégorie avant de la supprimer."},
                            status=status.HTTP_400_BAD_REQUEST)
        return super().destroy(request, *args, **kwargs)


class SupplierViewSet(viewsets.ModelViewSet):
    """Ajout et modification : admin et vendeuse. Suppression : admin."""

    serializer_class = SupplierSerializer
    queryset = Supplier.objects.annotate(product_count=Count("products"))

    def get_permissions(self):
        if self.action == "destroy":
            return [IsAuthenticated(), IsAdmin()]
        return [IsAuthenticated()]


class ProductViewSet(viewsets.ModelViewSet):
    """Admin et vendeuse modifient les fiches et les prix ; seule l'admin supprime (archive)."""

    serializer_class = ProductSerializer

    def get_permissions(self):
        if self.action == "destroy":
            return [IsAuthenticated(), IsAdmin()]
        return super().get_permissions()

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

    @action(detail=True, url_path="price-history")
    def price_history(self, request, pk=None):
        rows = self.get_object().price_history.select_related("user")[:100]
        return Response(PriceHistorySerializer(rows, many=True).data)

    def destroy(self, request, *args, **kwargs):
        product = self.get_object()
        if product.movements.exists() or product.invoice_lines.exists() or product.receipt_lines.exists() or product.loan_lines.exists():
            # On garde l'historique : archivage plutôt que suppression.
            product.is_active = False
            product.save(update_fields=["is_active"])
            record(request.user, AuditLog.PRODUCT_ARCHIVED, product, {"is_active": [True, False]})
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


def date_param(value, name):
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValidationError({name: "Date attendue au format AAAA-MM-JJ."})


# Entrée = le stock augmente (réception, retour, emprunt, ajustement +) ; sortie = il diminue (vente, prêt, ajustement −).
DIRECTIONS = {
    "entree": Q(type__in=StockMovement.INCOMING) | Q(type=StockMovement.ADJUSTMENT, quantity__gt=0),
    "sortie": Q(type__in=StockMovement.OUTGOING) | Q(type=StockMovement.ADJUSTMENT, quantity__lte=0),
}
REPORT_MAX_ROWS = 5000


def _report_side(qs, direction):
    """Lignes et totaux d'un côté du bon (entrées ou sorties) : quantité en valeur absolue, montant = quantité × prix."""
    rows, units, amount = [], 0, Decimal("0")
    for mv in qs.filter(DIRECTIONS[direction])[: REPORT_MAX_ROWS + 1]:
        if len(rows) == REPORT_MAX_ROWS:
            return {"rows": rows, "units": units, "amount": amount, "truncated": True}
        qty = abs(mv.signed_quantity)
        total = (mv.unit_price * qty).quantize(Decimal("0.001"))
        doc = mv.invoice or mv.receipt or mv.loan
        rows.append({
            "date": timezone.localtime(mv.created_at).isoformat(), "product": mv.product.name,
            "brand": mv.product.brand, "type_label": mv.get_type_display(), "quantity": qty,
            "unit_price": mv.unit_price, "amount": total, "document": doc.number if doc else "",
        })
        units += qty
        amount += total
    return {"rows": rows, "units": units, "amount": amount, "truncated": False}


class MovementViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Registre des mouvements : lecture et export CSV pour tous, ajustements pour l'admin.

    Les autres mouvements naissent de leur document : facture (SALE), bon de réception
    (SUPPLIER_DELIVERY), prêt ou emprunt (LOAN_*).
    """

    serializer_class = StockMovementSerializer

    def get_permissions(self):
        if self.action == "create":
            return [IsAuthenticated(), IsAdmin()]
        return super().get_permissions()

    def filtered(self):
        qs = StockMovement.objects.select_related("product", "lot", "partner", "user", "invoice", "receipt", "loan")
        p = self.request.query_params
        if t := p.get("type"):
            types = t.split(",")
            known = {k for k, _ in StockMovement.TYPES}
            if not set(types) <= known:
                raise ValidationError({"type": "Type de mouvement inconnu."})
            qs = qs.filter(type__in=types)
        if d := p.get("direction"):
            if d not in DIRECTIONS:
                raise ValidationError({"direction": "Choisissez « entree » ou « sortie »."})
            qs = qs.filter(DIRECTIONS[d])
        for param, field in (("product", "product_id"), ("partner", "partner_id"), ("user", "user_id")):
            if value := p.get(param):
                qs = qs.filter(**{field: int_param(value, param, 1, 2**31)})
        if d := p.get("date_from"):
            qs = qs.filter(created_at__date__gte=date_param(d, "date_from"))
        if d := p.get("date_to"):
            qs = qs.filter(created_at__date__lte=date_param(d, "date_to"))
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(product__name__icontains=q) | Q(product__brand__icontains=q) | Q(product__barcode__icontains=q))
        return qs

    def get_queryset(self):
        return self.filtered()[: int_param(self.request.query_params.get("limit", 200), "limit", 1, 1000)]

    def create(self, request, *args, **kwargs):
        ser = AdjustmentSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        movements = ser.save()
        return Response(StockMovementSerializer(movements, many=True).data, status=status.HTTP_201_CREATED)

    @action(detail=False)
    def facets(self, request):
        """Choix des filtres : types, partenaires et personnes qui ont déjà fait des mouvements."""
        User = get_user_model()
        users = User.objects.filter(pk__in=StockMovement.objects.exclude(user=None).values("user")).order_by("username")
        return Response({
            "types": [{"value": k, "label": v} for k, v in StockMovement.TYPES],
            "partners": list(PartnerParapharmacy.objects.values("id", "name")),
            "users": [{"id": u.id, "name": u.get_full_name() or u.username} for u in users],
        })

    @action(detail=False)
    def report(self, request):
        """Données du bon de réception d'une période : entrées d'un côté, sorties de l'autre, avec leurs totaux."""
        p = request.query_params
        start, end = date_param(p.get("date_from", ""), "date_from"), date_param(p.get("date_to", ""), "date_to")
        if start > end:
            raise ValidationError({"date_to": "La date de fin doit être après la date de début."})
        qs = (StockMovement.objects.select_related("product", "invoice", "receipt", "loan")
              .filter(created_at__date__gte=start, created_at__date__lte=end).order_by("created_at", "id"))
        entries, exits = _report_side(qs, "entree"), _report_side(qs, "sortie")
        side = lambda s: {"lines": len(s["rows"]), "units": s["units"], "amount": s["amount"]}  # noqa: E731
        return Response({
            "date_from": start, "date_to": end, "generated_at": timezone.localtime().isoformat(),
            "company": company_block(),
            "entries": entries["rows"], "exits": exits["rows"],
            "totals": {"entries": side(entries), "exits": side(exits)},
            "truncated": entries["truncated"] or exits["truncated"],
        })

    @action(detail=False)
    def export(self, request):
        """CSV pour Excel (séparateur « ; », décimales à virgule, UTF-8 avec BOM), mêmes filtres que la liste."""
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="mouvements-{timezone.localdate():%Y%m%d}.csv"'
        response.write("\ufeff")
        writer = csv.writer(response, delimiter=";")
        writer.writerow(["Date", "Type", "Produit", "Marque", "Code-barres", "Lot", "Quantité", "Prix unitaire (DT)",
                         "Partenaire", "Utilisateur", "Document", "Motif", "Note"])
        for mv in self.filtered().iterator(chunk_size=500):
            doc = mv.invoice or mv.receipt or mv.loan
            writer.writerow([
                timezone.localtime(mv.created_at).strftime("%d/%m/%Y %H:%M"),
                mv.get_type_display(), mv.product.name, mv.product.brand, mv.product.barcode,
                mv.lot.lot_number if mv.lot else "", mv.signed_quantity, f"{mv.unit_price:.3f}".replace(".", ","),
                mv.partner.name if mv.partner else "", (mv.user.get_full_name() or mv.user.username) if mv.user else "",
                doc.number if doc else "", mv.get_reason_display(), mv.note,
            ])
        return response


class InvoiceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Factures : création pour tous ; annulation et correction de l'en-tête (client, note) pour l'admin.
    Les lignes d'une facture émise ne se modifient jamais."""

    serializer_class = InvoiceSerializer

    def get_queryset(self):
        qs = Invoice.objects.select_related("client").prefetch_related("lines__product")
        p = self.request.query_params
        if q := p.get("q", "").strip():
            qs = qs.filter(
                Q(number__icontains=q) | Q(client__number__icontains=q)
                | Q(client__first_name__icontains=q) | Q(client__last_name__icontains=q)
            )
        return qs[: int_param(p.get("limit", 200), "limit", 1, 1000)] if self.action == "list" else qs

    def retrieve(self, request, pk=None):
        return Response(InvoiceSerializer(self.get_object(), context={"detail": True}).data)

    def create(self, request):
        ser = InvoiceCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        invoice = create_invoice(ser.validated_data, user=request.user)
        return Response(InvoiceSerializer(self.get_queryset().get(pk=invoice.pk)).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        if not IsAdmin().has_permission(request, self):
            raise PermissionDenied("Seul l'administrateur peut modifier une facture.")
        ser = InvoiceUpdateSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        update_invoice(self.get_object(), ser.validated_data, user=request.user)
        return Response(InvoiceSerializer(self.get_queryset().get(pk=pk), context={"detail": True}).data)

    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsAdmin])
    def cancel(self, request, pk=None):
        cancel_invoice(self.get_object(), user=request.user)
        return Response(InvoiceSerializer(self.get_queryset().get(pk=pk), context={"detail": True}).data)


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
        if key not in by_month:
            continue
        if r["type"] in StockMovement.INCOMING:
            by_month[key]["in"] += r["qty"]
        elif r["type"] in StockMovement.OUTGOING:
            by_month[key]["out"] += r["qty"]
            if r["type"] == StockMovement.SALE:
                by_month[key]["revenue"] += float(r["amount"])
    monthly = [
        {"label": MONTHS_FR[m - 1], "year": y, "partial": (y, m) == months[-1], **by_month[(y, m)]}
        for y, m in months
    ]

    # Rotation : unités vendues sur 30 jours
    last30 = timezone.now() - timedelta(days=30)
    top = (
        valid_moves.filter(type=StockMovement.SALE, created_at__gte=last30)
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
        agg = valid_moves.filter(type=StockMovement.SALE, created_at__gte=a, created_at__lt=b).aggregate(
            v=Coalesce(Sum(money), Value(Decimal("0")), output_field=DecimalField()), u=Coalesce(Sum("quantity"), 0))
        return float(agg["v"]), agg["u"]

    now = timezone.now()
    cur, cur_units = sales_between(now - timedelta(days=30), now)
    prev, _ = sales_between(now - timedelta(days=60), now - timedelta(days=30))
    data = {
        "generated_at": timezone.now(),
        "financials": True,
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
    }
    return Response(data if is_admin(request.user) else without_financials(data))


def without_financials(data):
    """Vue vendeuse : mêmes alertes de stock, sans valeurs ni chiffre d'affaires (rapports admin)."""
    for key in ("stock_value", "retail_value", "at_risk_value"):
        data["kpis"].pop(key)
    for rows, key in ((data["monthly"], "revenue"), (data["top_products"], "revenue"),
                      (data["categories"], "value"), (data["reorder"], "cost")):
        for row in rows:
            row.pop(key)
    data["revenue_trend"] = None
    data["financials"] = False
    return data
