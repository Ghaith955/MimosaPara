"""Prix de vente calculé à partir du prix d'achat et de la marge saisie dans la fiche produit."""
from decimal import ROUND_HALF_UP, Decimal

MILLIME = Decimal("0.001")


def sale_price_for(purchase_price, marge_vente):
    """prix_vente = prix_achat × (1 + marge_vente / 100), arrondi au millime (3 décimales, comme le dinar)."""
    return (Decimal(purchase_price) * (1 + Decimal(marge_vente) / 100)).quantize(MILLIME, rounding=ROUND_HALF_UP)
