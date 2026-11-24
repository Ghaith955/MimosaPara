import { useEffect, useMemo, useState } from 'react'
import { ArrowDownToLine, ArrowUpFromLine, SlidersHorizontal } from 'lucide-react'
import { api } from '../lib/api'
import { n, date } from '../lib/format'
import { Field, Modal, useToast, useFocusFirstError } from './ui'

const TYPES = [
  { key: 'in', label: 'Entrée', icon: ArrowDownToLine, reasons: ['purchase', 'return'] },
  { key: 'out', label: 'Sortie', icon: ArrowUpFromLine, reasons: ['sale', 'expired', 'damaged'] },
  { key: 'adjust', label: 'Ajustement', icon: SlidersHorizontal, reasons: ['inventory'] },
]
const REASONS = {
  purchase: 'Réception fournisseur',
  return: 'Retour client',
  sale: 'Vente',
  expired: 'Produit périmé',
  damaged: 'Casse / abîmé',
  inventory: 'Correction d’inventaire',
}

export default function MovementModal({ initial = {}, onClose, onSaved }) {
  const toast = useToast()
  const [products, setProducts] = useState([])
  const [form, setForm] = useState({
    type: 'in',
    reason: 'purchase',
    product: '',
    quantity: 1,
    lot: '',
    lot_number: '',
    expiry_date: '',
    unit_price: '',
    note: '',
    ...initial,
  })
  const [errors, setErrors] = useState({})
  useFocusFirstError(errors, 'mv-form')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.products().then((ps) => setProducts(ps.filter((p) => p.is_active)))
  }, [])

  const product = useMemo(() => products.find((p) => String(p.id) === String(form.product)), [products, form.product])
  const lots = product?.lots.filter((l) => l.quantity > 0) || []
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))

  const pickType = (t) => {
    const def = TYPES.find((x) => x.key === t)
    setForm((f) => ({ ...f, type: t, reason: def.reasons[0], lot: '' }))
  }

  async function submit(e) {
    e.preventDefault()
    setSaving(true)
    setErrors({})
    const price =
      form.unit_price !== '' ? form.unit_price : form.type === 'in' ? product?.purchase_price : product?.sale_price
    const body = {
      type: form.type,
      reason: form.reason,
      product: Number(form.product),
      quantity: Number(form.quantity),
      unit_price: price || 0,
      note: form.note,
    }
    if (form.lot) body.lot = Number(form.lot)
    if (form.type === 'in' && !form.lot) {
      body.lot_number = form.lot_number
      body.expiry_date = form.expiry_date || undefined
    }
    try {
      await api.createMovement(body)
      toast(form.type === 'in' ? 'Entrée enregistrée' : form.type === 'out' ? 'Sortie enregistrée' : 'Ajustement enregistré')
      onSaved?.()
      onClose()
    } catch (err) {
      setErrors(err.fields || {})
      toast(err.message, 'danger')
    } finally {
      setSaving(false)
    }
  }

  const err = (k) => errors[k]?.[0]
  const reasons = TYPES.find((t) => t.key === form.type).reasons

  return (
    <Modal
      title="Nouveau mouvement de stock"
      onClose={onClose}
      footer={
        <>
          <span className="spacer" />
          <button type="button" className="btn btn--ghost" onClick={onClose}>Annuler</button>
          <button className="btn btn--primary" form="mv-form" disabled={saving || !form.product}>
            {saving ? 'Enregistrement…' : `Enregistrer ${form.type === 'in' ? 'l’entrée' : form.type === 'out' ? 'la sortie' : 'l’ajustement'}`}
          </button>
        </>
      }
    >
      <form id="mv-form" className="form" onSubmit={submit} autoComplete="off">
        <div className="typepick field--span2" role="radiogroup" aria-label="Type de mouvement">
          {TYPES.map(({ key, label, icon: Icon }) => (
            <button type="button" key={key} role="radio" aria-checked={form.type === key} className={`typepick__opt typepick__opt--${key} ${form.type === key ? 'is-on' : ''}`} onClick={() => pickType(key)}>
              <Icon size={18} /> {label}
            </button>
          ))}
        </div>

        <Field label="Produit" error={err('product')} span={2}>
          <select required value={form.product} onChange={(e) => setForm((f) => ({ ...f, product: e.target.value, lot: '' }))}>
            <option value="" disabled>Choisir un produit…</option>
            {products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.brand} — {p.name} ({p.quantity} en stock)
              </option>
            ))}
          </select>
        </Field>

        <Field label="Motif" error={err('reason')}>
          <select value={form.reason} onChange={set('reason')}>
            {reasons.map((r) => <option key={r} value={r}>{REASONS[r]}</option>)}
          </select>
        </Field>

        <Field
          label={form.type === 'adjust' ? 'Écart (+ ou −)' : 'Quantité'}
          error={err('quantity')}
          hint={form.type === 'out' && product ? `${n(product.quantity)} disponible(s)` : form.type === 'adjust' ? 'Ex. −2 si deux unités manquent' : null}
        >
          <input type="number" required value={form.quantity} min={form.type === 'adjust' ? undefined : 1} onChange={set('quantity')} />
        </Field>

        {form.type === 'in' ? (
          <>
            <Field label="Lot existant" hint="Laissez vide pour un nouveau lot">
              <select value={form.lot} onChange={set('lot')} disabled={!product}>
                <option value="">Nouveau lot</option>
                {lots.map((l) => <option key={l.id} value={l.id}>{l.lot_number} · exp. {date(l.expiry_date)}</option>)}
              </select>
            </Field>
            {!form.lot && (
              <>
                <Field label="N° de lot" error={err('lot_number')}>
                  <input value={form.lot_number} onChange={set('lot_number')} required />
                </Field>
                <Field label="Date de péremption" error={err('expiry_date')}>
                  <input type="date" value={form.expiry_date} onChange={set('expiry_date')} required />
                </Field>
              </>
            )}
          </>
        ) : (
          <Field label="Lot" hint={form.type === 'out' ? 'Par défaut : le lot qui expire en premier' : null} error={err('lot')} span={form.type === 'out' ? 2 : 1}>
            <select value={form.lot} onChange={set('lot')} disabled={!product}>
              <option value="">Automatique (premier périmé, premier sorti)</option>
              {lots.map((l) => <option key={l.id} value={l.id}>{l.lot_number} · {l.quantity} u. · exp. {date(l.expiry_date)}</option>)}
            </select>
          </Field>
        )}

        <Field label="Note" span={2}>
          <input value={form.note} onChange={set('note')} placeholder="Facultatif — n° de bon de livraison, client…" />
        </Field>
      </form>
    </Modal>
  )
}
