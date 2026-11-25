// Stock vendable : les lots périmés ne se vendent pas et ne se prêtent pas (même règle que le serveur).
export const sellable = (p) =>
  p.lots.filter((l) => l.quantity > 0 && l.days_left >= 0).reduce((s, l) => s + l.quantity, 0)

export const MOVEMENT_TYPES = {
  SUPPLIER_DELIVERY: { label: 'Réception fournisseur', sign: 1 },
  SALE: { label: 'Vente', sign: -1 },
  SALE_RETURN: { label: 'Annulation de vente', sign: 1 },
  LOAN_OUT: { label: 'Prêt à une parapharmacie', sign: -1 },
  LOAN_IN: { label: 'Emprunt à une parapharmacie', sign: 1 },
  LOAN_RETURN_RECEIVED: { label: 'Retour de prêt reçu', sign: 1 },
  LOAN_RETURN_SENT: { label: 'Retour d’emprunt rendu', sign: -1 },
  ADJUSTMENT: { label: 'Ajustement', sign: 0 },
}

export const ADJUSTMENT_REASONS = [
  { value: 'inventory', label: 'Correction d’inventaire' },
  { value: 'expired', label: 'Produit périmé' },
  { value: 'damaged', label: 'Casse / abîmé' },
  { value: 'customer_return', label: 'Retour client' },
  { value: 'other', label: 'Autre (préciser)' },
]

/** Lien vers le document à l'origine d'un mouvement. */
export const documentPath = (doc) =>
  doc && { invoice: `/factures/${doc.id}`, receipt: `/receptions/${doc.id}`, loan: `/prets/${doc.id}` }[doc.kind]
