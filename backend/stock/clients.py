"""Fiches clients : numéro CLT-00001 automatique, matricule fiscal facultatif (clients professionnels)."""
from django.db.models import Count, Q
from rest_framework import mixins, serializers, viewsets

from .fiscal import MatriculeFiscalField
from .models import Client


class ClientSerializer(serializers.ModelSerializer):
    matricule_fiscal = MatriculeFiscalField()
    full_name = serializers.CharField(read_only=True)
    invoice_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Client
        fields = ["id", "number", "first_name", "last_name", "full_name", "matricule_fiscal", "created_at", "invoice_count"]
        read_only_fields = ["number", "created_at"]
        extra_kwargs = {
            "first_name": {"error_messages": {"blank": "Indiquez le prénom."}},
            "last_name": {"required": True, "allow_blank": False, "error_messages": {"blank": "Indiquez le nom.", "required": "Indiquez le nom."}},
        }

    def validate_first_name(self, value):
        return " ".join(value.split())

    def validate_last_name(self, value):
        return " ".join(value.split())


class ClientViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                    mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Pas de suppression : un client reste lié à ses factures."""

    serializer_class = ClientSerializer

    def get_queryset(self):
        from .views import int_param

        qs = Client.objects.annotate(invoice_count=Count("invoices"))
        p = self.request.query_params
        if q := p.get("q", "").strip():
            for word in q.split():
                qs = qs.filter(
                    Q(number__icontains=word) | Q(first_name__icontains=word)
                    | Q(last_name__icontains=word) | Q(matricule_fiscal__icontains=word.replace("/", ""))
                )
        if self.action == "list":
            return qs[: int_param(p.get("limit", 200), "limit", 1, 1000)]
        return qs
