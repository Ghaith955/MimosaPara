"""Recettes (admin) : l'argent encaissé par les factures client sur une période choisie, et son export CSV.

Une facture compte à la date de son émission. Les factures annulées ne comptent pas : elles sont
seulement signalées (nombre et montant). Les montants de chaque facture sont ceux imprimés dessus
(HT et TVA par taux, calculés comme sur la facture), puis additionnés.
"""
import csv
from collections import OrderedDict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .invoices import invoice_totals
from .models import Invoice
from .permissions import IsAdmin

MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]
MAX_DAYS = 3660  # dix ans
ZERO = Decimal("0")


def _date(value, name):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValidationError({name: "Date attendue au format AAAA-MM-JJ."})


def period(params):
    """(début, fin) inclus. Par défaut : le mois en cours."""
    today = timezone.localdate()
    start = _date(params["date_from"], "date_from") if params.get("date_from") else today.replace(day=1)
    end = _date(params["date_to"], "date_to") if params.get("date_to") else today
    if end < start:
        raise ValidationError({"date_to": "La date de fin doit être après la date de début."})
    if (end - start).days > MAX_DAYS:
        raise ValidationError({"date_to": "Période trop longue : dix ans au plus."})
    return start, end


def invoices_between(start, end):
    tz = timezone.get_current_timezone()
    lo = timezone.make_aware(datetime.combine(start, time.min), tz)
    hi = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), tz)
    return (Invoice.objects.filter(created_at__gte=lo, created_at__lt=hi)
            .select_related("client").prefetch_related("lines").order_by("created_at", "id"))


def _money(d):
    return {k: str(v) for k, v in d.items()}


def summary(start, end, group="day"):
    by_period = OrderedDict()
    by_rate = {}
    total = {"ht": ZERO, "tva": ZERO, "ttc": ZERO}
    count = items = 0
    cancelled = {"count": 0, "ttc": ZERO}
    for inv in invoices_between(start, end):
        rows, t = invoice_totals(inv)
        if inv.cancelled_at:
            cancelled["count"] += 1
            cancelled["ttc"] += t["ttc"]
            continue
        day = timezone.localtime(inv.created_at).date()
        key = day.isoformat() if group == "day" else day.strftime("%Y-%m")
        row = by_period.setdefault(key, {"count": 0, "ht": ZERO, "tva": ZERO, "ttc": ZERO})
        row["count"] += 1
        for k in total:
            row[k] += t[k]
            total[k] += t[k]
        for r in rows:
            acc = by_rate.setdefault(r["rate"], {"ht": ZERO, "tva": ZERO, "ttc": ZERO})
            for k in acc:
                acc[k] += r[k]
        count += 1
        items += sum(l.quantity for l in inv.lines.all())

    def label(key):
        if group == "day":
            return date.fromisoformat(key).strftime("%d/%m/%Y")
        y, m = key.split("-")
        return f"{MONTHS[int(m) - 1].capitalize()} {y}"

    return {
        "date_from": start, "date_to": end, "group": group,
        "totals": {**_money(total), "count": count, "items": items,
                   "average": str((total["ttc"] / count).quantize(Decimal("0.001")) if count else ZERO)},
        "cancelled": {"count": cancelled["count"], "ttc": str(cancelled["ttc"])},
        "rates": [{"rate": str(rate), **_money(v)} for rate, v in sorted(by_rate.items())],
        "rows": [{"period": k, "label": label(k), "count": v["count"], **_money({x: v[x] for x in ("ht", "tva", "ttc")})}
                 for k, v in by_period.items()],
    }


def _group(params):
    g = params.get("group", "day")
    if g not in ("day", "month"):
        raise ValidationError({"group": "Choisissez « day » ou « month »."})
    return g


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsAdmin])
def revenue(request):
    start, end = period(request.query_params)
    return Response(summary(start, end, _group(request.query_params)))


def _num(v):
    return f"{v:.3f}".replace(".", ",")


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsAdmin])
def revenue_export(request):
    """CSV pour Excel (« ; », virgule décimale, UTF-8 avec BOM) : une ligne par facture, puis le total."""
    start, end = period(request.query_params)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="recettes-{start:%Y%m%d}-{end:%Y%m%d}.csv"'
    response.write("﻿")
    w = csv.writer(response, delimiter=";")
    w.writerow([f"Recettes du {start:%d/%m/%Y} au {end:%d/%m/%Y}"])
    w.writerow(["Date", "Heure", "Facture", "Client", "Articles", "Total HT (DT)", "TVA (DT)", "Total TTC (DT)", "État"])
    total = {"ht": ZERO, "tva": ZERO, "ttc": ZERO}
    count = 0
    for inv in invoices_between(start, end):
        _, t = invoice_totals(inv)
        when = timezone.localtime(inv.created_at)
        ok = inv.cancelled_at is None
        w.writerow([when.strftime("%d/%m/%Y"), when.strftime("%H:%M"), inv.number,
                    inv.client.full_name if inv.client else "", sum(l.quantity for l in inv.lines.all()),
                    _num(t["ht"]), _num(t["tva"]), _num(t["ttc"]), "Émise" if ok else "Annulée (non comptée)"])
        if ok:
            count += 1
            for k in total:
                total[k] += t[k]
    w.writerow([])
    w.writerow(["Total encaissé", "", f"{count} facture(s)", "", "", _num(total["ht"]), _num(total["tva"]), _num(total["ttc"]), ""])
    return response
