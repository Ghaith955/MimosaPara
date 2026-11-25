"""Toute variation de stock passe par ici : un mouvement par lot touché, dans la transaction de l'appelant.

`take` sort du stock (FEFO, lots verrouillés, jamais en négatif), `put` fait entrer dans un lot.
Les appelants (facture, réception, prêt, ajustement) ouvrent la transaction : si une ligne échoue,
tout le document est annulé et le stock reste intact.
"""
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Lot, StockMovement


def fefo_lots(product, *, include_expired=False):
    """Lots à sortir, celui qui expire le plus tôt d'abord. Par défaut, jamais un lot périmé."""
    qs = product.lots.filter(quantity__gt=0).order_by("expiry_date", "id")
    return qs if include_expired else qs.filter(expiry_date__gte=timezone.localdate())


def available(product, *, include_expired=False):
    return sum(lot.quantity for lot in fefo_lots(product, include_expired=include_expired))


def _locked(lot):
    return Lot.objects.select_for_update().get(pk=lot.pk)


def take(product, quantity, *, type, user=None, lots=None, include_expired=False, field="quantity", **fields):
    """Sort `quantity` unités, lot par lot dans l'ordre de `lots` (FEFO par défaut).

    Refuse (ValidationError sur `field`) toute sortie qui ferait passer le stock sous zéro.
    Les lots sont relus verrouillés : deux caisses ne vendent pas la même boîte (PostgreSQL).
    """
    if quantity <= 0:
        raise ValidationError({field: "La quantité doit être supérieure à 0."})
    if lots is None:
        lots = fefo_lots(product, include_expired=include_expired).select_for_update()
    lots = [_locked(lot) for lot in lots]
    stock = sum(lot.quantity for lot in lots)
    if quantity > stock:
        raise ValidationError({field: f"Stock insuffisant pour {product.name} : {stock} unité(s) disponible(s)."})
    sign = -1 if type == StockMovement.ADJUSTMENT else 1
    movements, remaining = [], quantity
    for lot in lots:
        if remaining == 0:
            break
        n = min(lot.quantity, remaining)
        if n == 0:
            continue
        lot.quantity -= n
        lot.save(update_fields=["quantity"])
        movements.append(StockMovement.objects.create(
            product=product, lot=lot, type=type, quantity=n * sign, user=user, **fields
        ))
        remaining -= n
    return movements


def put(product, quantity, *, type, lot, user=None, **fields):
    """Fait entrer `quantity` unités dans `lot`."""
    if quantity <= 0:
        raise ValidationError({"quantity": "La quantité doit être supérieure à 0."})
    lot = _locked(lot)
    lot.quantity += quantity
    lot.save(update_fields=["quantity"])
    return StockMovement.objects.create(product=product, lot=lot, type=type, quantity=quantity, user=user, **fields)


def receiving_lot(product, lot_number, expiry_date):
    """Lot qui reçoit une livraison ou un emprunt.

    Sans numéro, les boîtes sont rangées par date : « SL-20271231 ». Un numéro déjà connu
    avec une autre date est refusé (deux lots différents ne peuvent pas porter le même numéro).
    """
    number = (lot_number or "").strip() or f"SL-{expiry_date:%Y%m%d}"
    lot, created = Lot.objects.get_or_create(product=product, lot_number=number, defaults={"expiry_date": expiry_date})
    if not created and lot.expiry_date != expiry_date:
        raise ValidationError({"lot_number": (
            f"Le lot {number} de {product.name} existe déjà avec la date du {lot.expiry_date:%d/%m/%Y}."
        )})
    return lot


def first_message(exc):
    """Premier message lisible d'une ValidationError (dict ou liste imbriqués)."""
    detail = exc.detail
    while isinstance(detail, (dict, list)):
        detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
    return str(detail)
