"""Journal d'audit : écrit dans la même transaction que le changement qu'il décrit.

Lecture réservée à l'admin (GET /api/audit/), aucune écriture par l'API : le journal ne se modifie pas.
"""
from datetime import date, datetime
from decimal import Decimal

from rest_framework import mixins, serializers, viewsets
from rest_framework.permissions import IsAuthenticated

from .models import AuditLog
from .permissions import IsAdmin


def _plain(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def record(user, action, obj=None, changes=None, label=""):
    """Ajoute une ligne au journal. `changes` : {"champ": [ancien, nouveau]} ou valeurs simples."""
    return AuditLog.objects.create(
        user=user if user is not None and user.is_authenticated else None,
        action=action,
        object_type=obj._meta.model_name if obj is not None else "",
        object_id=str(obj.pk) if obj is not None else "",
        label=(label or (str(obj) if obj is not None else ""))[:200],
        changes=_plain(changes or {}),
    )


def diff(before, after, fields):
    """{"champ": [ancien, nouveau]} pour les seuls champs qui ont changé."""
    return {f: [before.get(f), after.get(f)] for f in fields if before.get(f) != after.get(f)}


class AuditLogSerializer(serializers.ModelSerializer):
    action_label = serializers.CharField(source="get_action_display", read_only=True)
    user_name = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = ["id", "created_at", "user", "user_name", "action", "action_label", "object_type", "object_id", "label", "changes"]

    def get_user_name(self, obj):
        return (obj.user.get_full_name() or obj.user.username) if obj.user else "—"


class AuditLogViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = AuditLogSerializer
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_queryset(self):
        from .views import date_param, int_param

        qs = AuditLog.objects.select_related("user")
        p = self.request.query_params
        if action := p.get("action"):
            qs = qs.filter(action=action)
        if user := p.get("user"):
            qs = qs.filter(user_id=int_param(user, "user", 1, 2**31))
        if d := p.get("date_from"):
            qs = qs.filter(created_at__date__gte=date_param(d, "date_from"))
        if d := p.get("date_to"):
            qs = qs.filter(created_at__date__lte=date_param(d, "date_to"))
        if q := p.get("q", "").strip():
            qs = qs.filter(label__icontains=q)
        return qs[: int_param(p.get("limit", 300), "limit", 1, 2000)]
