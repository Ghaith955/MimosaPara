"""Prêts et emprunts entre parapharmacies (admin et vendeuse).

Prêt (OUT)    : LOAN_OUT à la création, LOAN_RETURN_RECEIVED quand le partenaire rend.
Emprunt (IN)  : LOAN_IN à la création, LOAN_RETURN_SENT quand nous rendons.
Retours partiels permis, jamais au-delà de ce qui reste dû. Statut : OPEN → PARTIALLY_RETURNED → CLOSED.
"""
from collections import defaultdict

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .audit import record
from .fiscal import MatriculeFiscalField
from .inventory import fefo_lots, first_message, put, receiving_lot, take
from .models import AuditLog, CompanySettings, Loan, LoanLine, Lot, PartnerParapharmacy, Product, StockMovement
from .permissions import IsAdmin
from .receipts import next_number, user_name

LOAN_PREFIX = {Loan.OUT: "PR", Loan.IN: "EM"}


# ---------- Parapharmacies partenaires ----------

class PartnerSerializer(serializers.ModelSerializer):
    matricule_fiscal = MatriculeFiscalField()
    open_loans = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = PartnerParapharmacy
        fields = ["id", "name", "address", "phone", "contact_name", "matricule_fiscal", "open_loans", "created_at"]
        read_only_fields = ["created_at"]
        extra_kwargs = {"name": {"error_messages": {"blank": "Indiquez le nom de la parapharmacie."}}}


class PartnerViewSet(viewsets.ModelViewSet):
    """Création et modification : admin et vendeuse. Suppression : admin, et seulement sans prêt."""

    serializer_class = PartnerSerializer

    def get_queryset(self):
        return PartnerParapharmacy.objects.annotate(open_loans=Count("loans", filter=~Q(loans__status=Loan.CLOSED)))

    def get_permissions(self):
        if self.action == "destroy":
            return [IsAuthenticated(), IsAdmin()]
        return super().get_permissions()

    def perform_destroy(self, partner):
        if partner.loans.exists() or partner.movements.exists():
            raise ValidationError({"detail": "Cette parapharmacie a un historique de prêts : elle ne peut pas être supprimée."})
        partner.delete()

    @action(detail=False)
    def balances(self, request):
        return Response(partner_balances())


# ---------- Prêts / emprunts ----------

class LoanLineSerializer(serializers.ModelSerializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.filter(is_active=True))
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_brand = serializers.CharField(source="product.brand", read_only=True)
    quantity = serializers.IntegerField(min_value=1, error_messages={"min_value": "La quantité doit être supérieure à 0."})
    pending = serializers.IntegerField(read_only=True)
    lot_number = serializers.CharField(max_length=40, required=False, allow_blank=True)
    expiry_date = serializers.DateField(required=False, allow_null=True)

    class Meta:
        model = LoanLine
        fields = ["id", "product", "product_name", "product_brand", "quantity", "quantity_returned", "pending",
                  "lot_number", "expiry_date"]
        read_only_fields = ["quantity_returned"]


class LoanSerializer(serializers.ModelSerializer):
    partner = serializers.PrimaryKeyRelatedField(queryset=PartnerParapharmacy.objects.all(),
                                                 error_messages={"required": "Choisissez la parapharmacie.",
                                                                 "null": "Choisissez la parapharmacie."})
    partner_name = serializers.CharField(source="partner.name", read_only=True)
    direction_label = serializers.CharField(source="get_direction_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    lines = LoanLineSerializer(many=True, allow_empty=False, error_messages={"empty": "Ajoutez au moins un produit."})
    created_by_name = serializers.SerializerMethodField()
    days_open = serializers.SerializerMethodField()
    overdue = serializers.SerializerMethodField()
    pending_units = serializers.SerializerMethodField()

    class Meta:
        model = Loan
        fields = ["id", "number", "direction", "direction_label", "partner", "partner_name", "date", "status",
                  "status_label", "note", "lines", "pending_units", "days_open", "overdue", "created_at",
                  "created_by_name", "closed_at"]
        read_only_fields = ["number", "status", "created_at", "closed_at"]

    def get_created_by_name(self, obj):
        return user_name(obj.created_by)

    def get_days_open(self, obj):
        return (timezone.localdate() - obj.date).days

    def get_overdue(self, obj):
        alert = self.context.get("alert_days") or CompanySettings.load().loan_alert_days
        return obj.status != Loan.CLOSED and self.get_days_open(obj) > alert

    def get_pending_units(self, obj):
        return sum(line.pending for line in obj.lines.all())

    def validate_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError("La date ne peut pas être dans le futur.")
        return value

    def validate(self, attrs):
        products = [line["product"].id for line in attrs["lines"]]
        if len(products) != len(set(products)):
            raise ValidationError({"lines": ["Un même produit apparaît deux fois : regroupez les quantités sur une ligne."]})
        if attrs["direction"] == Loan.IN:
            for i, line in enumerate(attrs["lines"]):
                if not line.get("expiry_date"):
                    raise ValidationError({"lines": [f"Ligne {i + 1} : indiquez la date de péremption des produits empruntés."], "line": i})
                if line["expiry_date"] < timezone.localdate():
                    raise ValidationError({"lines": [f"Ligne {i + 1} : date de péremption déjà passée."], "line": i})
        return attrs

    @transaction.atomic
    def create(self, data):
        user = self.context["request"].user
        lines = data.pop("lines")
        loan = Loan.objects.create(number=next_number(Loan, LOAN_PREFIX[data["direction"]]), created_by=user, **data)
        common = {"user": user, "partner": loan.partner, "loan": loan, "note": f"{loan.get_direction_display()} {loan.number}"}
        for i, line in enumerate(lines):
            product = line["product"]
            if loan.direction == Loan.OUT:
                try:
                    take(product, line["quantity"], type=StockMovement.LOAN_OUT, unit_price=product.purchase_price, **common)
                except ValidationError as exc:
                    raise ValidationError({"lines": [f"Ligne {i + 1} : {first_message(exc)}"], "line": i})
                LoanLine.objects.create(loan=loan, product=product, quantity=line["quantity"])
            else:
                try:
                    lot = receiving_lot(product, line.get("lot_number", ""), line["expiry_date"])
                except ValidationError as exc:
                    raise ValidationError({"lines": [f"Ligne {i + 1} : {first_message(exc)}"], "line": i})
                put(product, line["quantity"], type=StockMovement.LOAN_IN, lot=lot, unit_price=product.purchase_price, **common)
                LoanLine.objects.create(loan=loan, product=product, quantity=line["quantity"],
                                        lot_number=lot.lot_number, expiry_date=line["expiry_date"], lot=lot)
        record(user, AuditLog.LOAN_CREATED, loan, {
            "direction": loan.get_direction_display(), "partner": loan.partner.name,
            "products": {line["product"].name: line["quantity"] for line in lines},
        }, label=f"{loan.number} · {loan.partner.name}")
        return loan


class ReturnLineInput(serializers.Serializer):
    line = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=0, error_messages={"min_value": "La quantité ne peut pas être négative."})


class ReturnInput(serializers.Serializer):
    lines = ReturnLineInput(many=True, allow_empty=False)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True)


@transaction.atomic
def record_return(loan, items, user, note=""):
    """Retour partiel ou total. Prêt : les boîtes reviennent dans les lots d'où elles sont parties.
    Emprunt : on rend d'abord le lot emprunté, puis les lots les plus proches de leur date."""
    loan = Loan.objects.select_for_update().get(pk=loan.pk)
    lines = {line.id: line for line in loan.lines.select_related("product", "lot")}
    wanted = [(i, item) for i, item in enumerate(items) if item["quantity"] > 0]
    if not wanted:
        raise ValidationError({"lines": ["Indiquez au moins une quantité rendue."]})
    rtype = StockMovement.LOAN_RETURN_RECEIVED if loan.direction == Loan.OUT else StockMovement.LOAN_RETURN_SENT
    common = {"user": user, "partner": loan.partner, "loan": loan,
              "note": note or f"Retour {loan.get_direction_display().lower()} {loan.number}"}
    for i, item in wanted:
        line = lines.get(item["line"])
        if line is None:
            raise ValidationError({"lines": [f"Ligne {i + 1} : cette ligne n'appartient pas à ce prêt."], "line": i})
        if item["quantity"] > line.pending:
            raise ValidationError({"lines": [
                f"{line.product.name} : {item['quantity']} rendu(s) alors qu'il en reste {line.pending} à rendre."
            ], "line": i})
        if loan.direction == Loan.OUT:
            _return_into_lent_lots(loan, line, item["quantity"], rtype, common)
        else:
            first = [line.lot] if line.lot and line.lot.quantity > 0 else []
            others = fefo_lots(line.product).exclude(pk__in=[lot.pk for lot in first])
            try:
                take(line.product, item["quantity"], type=rtype, lots=first + list(others),
                     unit_price=line.product.purchase_price, **common)
            except ValidationError as exc:
                raise ValidationError({"lines": [first_message(exc)], "line": i})
        line.quantity_returned += item["quantity"]
        line.save(update_fields=["quantity_returned"])
    status_before = loan.status
    loan.refresh_status()
    loan.save(update_fields=["status", "closed_at"])
    record(user, AuditLog.LOAN_RETURN, loan, {
        "status": [status_before, loan.status],
        "returned": {lines[item["line"]].product.name: item["quantity"] for _, item in wanted},
    }, label=f"{loan.number} · {loan.partner.name}")
    return loan


def _return_into_lent_lots(loan, line, quantity, rtype, common):
    """Remet chaque boîte rendue dans un lot d'où elle est partie, sans dépasser ce qui en était sorti."""
    lent, back = defaultdict(int), defaultdict(int)
    order = []
    for mv in loan.movements.filter(product=line.product, type__in=[StockMovement.LOAN_OUT, rtype]).order_by("id"):
        if mv.type == StockMovement.LOAN_OUT:
            if mv.lot_id not in lent:
                order.append(mv.lot_id)
            lent[mv.lot_id] += mv.quantity
        else:
            back[mv.lot_id] += mv.quantity
    remaining = quantity
    for lot_id in order:
        room = lent[lot_id] - back[lot_id]
        n = min(room, remaining)
        if n > 0 and lot_id is not None:
            put(line.product, n, type=rtype, lot=Lot.objects.get(pk=lot_id), unit_price=line.product.purchase_price, **common)
            remaining -= n
        if remaining == 0:
            return
    # Lot d'origine supprimé entre-temps : on range le reste dans le lot le plus récent du produit.
    lot = line.product.lots.order_by("-expiry_date", "-id").first()
    if lot is None:
        raise ValidationError({"lines": [f"{line.product.name} : aucun lot pour recevoir le retour."]})
    put(line.product, remaining, type=rtype, lot=lot, unit_price=line.product.purchase_price, **common)


class LoanViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """Un prêt ne se modifie ni ne se supprime : on enregistre des retours (ou l'admin ajuste le stock)."""

    serializer_class = LoanSerializer

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "alert_days": CompanySettings.load().loan_alert_days}

    def get_queryset(self):
        qs = Loan.objects.select_related("partner", "created_by").prefetch_related("lines__product")
        p = self.request.query_params
        if d := p.get("direction"):
            qs = qs.filter(direction=d)
        if st := p.get("status"):
            qs = qs.exclude(status=Loan.CLOSED) if st == "open" else qs.filter(status=st)
        if partner := p.get("partner"):
            qs = qs.filter(partner_id=partner)
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(number__icontains=q) | Q(partner__name__icontains=q))
        return qs

    @action(detail=True, methods=["post"])
    def returns(self, request, pk=None):
        ser = ReturnInput(data=request.data)
        ser.is_valid(raise_exception=True)
        record_return(self.get_object(), ser.validated_data["lines"], request.user, ser.validated_data.get("note", ""))
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)


def partner_balances():
    """Par partenaire et par produit : ce qu'il nous doit (nos prêts) et ce que nous lui devons (nos emprunts)."""
    alert = CompanySettings.load().loan_alert_days
    today = timezone.localdate()
    pending = (LoanLine.objects.exclude(loan__status=Loan.CLOSED)
               .values("loan__partner", "loan__direction", "product", "product__name", "product__brand")
               .annotate(qty=Sum("quantity"), back=Sum("quantity_returned")))
    owed = defaultdict(lambda: {"they_owe": [], "we_owe": []})
    for row in pending:
        left = row["qty"] - row["back"]
        if left <= 0:
            continue
        side = "they_owe" if row["loan__direction"] == Loan.OUT else "we_owe"
        owed[row["loan__partner"]][side].append(
            {"product": row["product"], "name": row["product__name"], "brand": row["product__brand"], "quantity": left}
        )
    open_loans = defaultdict(list)
    for loan in Loan.objects.exclude(status=Loan.CLOSED).prefetch_related("lines").order_by("date", "id"):
        days = (today - loan.date).days
        open_loans[loan.partner_id].append({
            "id": loan.id, "number": loan.number, "direction": loan.direction, "date": loan.date,
            "days_open": days, "overdue": days > alert, "status": loan.status,
            "pending_units": sum(line.pending for line in loan.lines.all()),
        })
    result = []
    for partner in PartnerParapharmacy.objects.all():
        side = owed.get(partner.id, {"they_owe": [], "we_owe": []})
        loans = open_loans.get(partner.id, [])
        result.append({
            "partner": {"id": partner.id, "name": partner.name, "phone": partner.phone, "contact_name": partner.contact_name},
            "they_owe": sorted(side["they_owe"], key=lambda r: r["name"]),
            "we_owe": sorted(side["we_owe"], key=lambda r: r["name"]),
            "open_loans": loans,
            "overdue": sum(1 for loan in loans if loan["overdue"]),
        })
    return {"alert_days": alert, "partners": result}
