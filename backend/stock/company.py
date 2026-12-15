"""Paramètres de la société (en-tête des factures, alerte des prêts). Lecture et modification : admin."""
from django.db import transaction
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .audit import diff, record
from .fiscal import MatriculeFiscalField, format_mf
from .models import AuditLog, CompanySettings
from .permissions import IsAdmin


class CompanySettingsSerializer(serializers.ModelSerializer):
    matricule_fiscal = MatriculeFiscalField()
    loan_alert_days = serializers.IntegerField(
        min_value=1, max_value=365,
        error_messages={"min_value": "Entre 1 et 365 jours.", "max_value": "Entre 1 et 365 jours."},
    )

    timbre_fiscal = serializers.DecimalField(
        max_digits=6, decimal_places=3, min_value=0, max_value=100, required=False,
        error_messages={"min_value": "Le timbre ne peut pas être négatif.", "max_value": "Montant trop élevé.",
                        "invalid": "Montant invalide (ex. 1,000)."},
    )

    class Meta:
        model = CompanySettings
        fields = ["name", "address", "phone", "matricule_fiscal", "loan_alert_days", "show_tva", "timbre_fiscal",
                  "updated_at"]
        read_only_fields = ["updated_at"]
        extra_kwargs = {"name": {"error_messages": {"blank": "Indiquez le nom de la société."}}}


def company_block():
    """Coordonnées imprimées en tête de facture."""
    c = CompanySettings.load()
    return {"name": c.name, "address": c.address, "phone": c.phone, "matricule_fiscal": format_mf(c.matricule_fiscal),
            "show_tva": c.show_tva}


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated, IsAdmin])
def company_settings(request):
    obj = CompanySettings.load()
    if request.method == "GET":
        return Response(CompanySettingsSerializer(obj).data)
    ser = CompanySettingsSerializer(obj, data=request.data, partial=True)
    ser.is_valid(raise_exception=True)
    fields = ["name", "address", "phone", "matricule_fiscal", "loan_alert_days", "show_tva", "timbre_fiscal"]
    before = {f: getattr(obj, f) for f in fields}
    with transaction.atomic():
        ser.save()
        changes = diff(before, {f: getattr(obj, f) for f in fields}, fields)
        if changes:
            record(request.user, AuditLog.SETTINGS_CHANGED, obj, changes, label="Paramètres de la société")
    return Response(ser.data)
