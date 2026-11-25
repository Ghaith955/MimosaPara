"""Règles fiscales tunisiennes : matricule fiscal et calcul HT / TVA / TTC."""
import re
from decimal import ROUND_HALF_UP, Decimal

from rest_framework import serializers

# 7 chiffres, lettre clé (toutes sauf I, O, U), code TVA, code catégorie, n° d'établissement.
MF_PATTERN = re.compile(r"^\d{7}[A-HJ-NP-TV-Z][APBDN][MPCNE]\d{3}$")
MF_ERROR = (
    "Matricule fiscal invalide. Format attendu : 7 chiffres, une lettre clé (sauf I, O, U), "
    "le code TVA (A, P, B, D ou N), la catégorie (M, P, C, N ou E) et 3 chiffres "
    "d'établissement. Exemple : 0000120/H/P/M/000."
)

MILLIME = Decimal("0.001")


def normalize_mf(value):
    """« 0000120/h/p/m/000 » ou « 0000120HPM000 » → « 0000120HPM000 ». Vide reste vide."""
    raw = re.sub(r"[\s/]", "", value or "").upper()
    if raw and not MF_PATTERN.match(raw):
        raise serializers.ValidationError(MF_ERROR)
    return raw


def format_mf(value):
    """Forme d'affichage : 0000120/H/P/M/000."""
    if not value or len(value) != 13:
        return value or ""
    return f"{value[:7]}/{value[7]}/{value[8]}/{value[9]}/{value[10:]}"


class MatriculeFiscalField(serializers.CharField):
    """Accepte le matricule avec ou sans barres, le stocke sans, l'affiche avec."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_blank", True)
        kwargs.setdefault("max_length", 24)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        return normalize_mf(super().to_internal_value(data))

    def to_representation(self, value):
        return format_mf(value)


def tax_breakdown(amounts):
    """Prix TTC → HT et TVA, par taux.

    `amounts` : paires (montant TTC, taux en %). Le HT est arrondi au millime par taux,
    la TVA est la différence : HT + TVA retombe toujours exactement sur le TTC.
    """
    by_rate = {}
    for ttc, rate in amounts:
        rate = Decimal(rate)
        by_rate[rate] = by_rate.get(rate, Decimal("0")) + Decimal(ttc)
    rows = []
    for rate in sorted(by_rate):
        ttc = by_rate[rate].quantize(MILLIME)
        ht = (ttc / (1 + rate / 100)).quantize(MILLIME, ROUND_HALF_UP)
        rows.append({"rate": rate, "ht": ht, "tva": ttc - ht, "ttc": ttc})
    total = {k: sum((r[k] for r in rows), Decimal("0")) for k in ("ht", "tva", "ttc")}
    return rows, total
