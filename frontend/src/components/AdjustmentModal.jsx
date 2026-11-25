import { useEffect, useMemo, useState } from 'react'
import { MinusCircle, PlusCircle } from 'lucide-react'
import { api } from '../lib/api'
import { n, date } from '../lib/format'
import { ADJUSTMENT_REASONS } from '../lib/stock'
import { Field, Modal, useToast, useFocusFirstError } from './ui'

const DIRECTIONS = [
  { key: 'out', label: 'Retirer du stock', icon: MinusCircle },
  { key: 'in', label: 'Ajouter au stock', icon: PlusCircle },
]

/**
 * Ajustement de stock (admin) : casse, périmés, correction d'inventaire… Motif obligatoire.
 * Les autres entrées et sorties passent par leur document : facture, bon de réception, prêt.
 */
export default function AdjustmentModal({ initial = {}, onClose, onSaved }) {
  const toast = useToast()
  const [products, setProducts] = useState([])
  const [form, setForm] = useState({
    direction: 'out',
    product: '',
    lot: '',
    quantity: 1,
    reason: '',
    note: '',
    ...initial,
  })
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  useFocusFirstError(errors, 'adjust-form')

  useEffect(() => {
    api.products().then((ps) => setProducts(ps.filter((p) => p.is_active)))
  }, [])

  const product = useMemo(() => products.find((p) => String(p.id) === String(form.product)), [products, form.product])
  const lots = product?.lots.filter((l) => form.direction === 'in' || l.quantity > 0) || []
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const err = (k) => errors[k]?.[0]

  async function submit(e) {
    e.preventDefault()
    setSaving(true)
    setErrors({})
    const qty = Math.abs(Number(form.quantity)) || 0
    try {
      await api.createMovement({
        product: Number(form.product),
        quantity: form.direction === 'out' ? -qty : qty,
        lot: form.lot ? Number(form.lot) : null,
        reason: form.reason,
        note: form.note,
      })
      toast('Ajustement enregistré')
      onSaved?.()
      onClose()
    } catch (er) {
      setErrors(er.fields || {})
      toast(er.message, 'danger')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal
      title="Ajustement de stock"
      onClose={onClose}
      footer={
        <>
          <span className="spacer" />
          <button type="button" className="btn btn--ghost" onClick={onClose}>Annuler</button>
          <button className="btn btn--primary" form="adjust-form" disabled={saving || !form.product}>
            {saving ? 'Enregistrement…' : 'Enregistrer l’ajustement'}
          </button>
        </>
      }
    >
      <form id="adjust-form" className="form" onSubmit={submit} autoComplete="off">
        <div className="typepick typepick--two field--span2" role="radiogroup" aria-label="Sens de l’ajustement">
          {DIRECTIONS.map(({ key, label, icon: Icon }) => (
            <button
              type="button"
              key={key}
              role="radio"
              aria-checked={form.direction === key}
              className={`typepick__opt typepick__opt--${key} ${form.direction === key ? 'is-on' : ''}`}
              onClick={() => setForm((f) => ({ ...f, direction: key, lot: '' }))}
            >
              <Icon size={18} /> {label}
            </button>
          ))}
        </div>

        <Field label="Produit" error={err('product')} span={2}>
          <select required value={form.product} onChange={(e) => setForm((f) => ({ ...f, product: e.target.value, lot: '' }))}>
            <option value="" disabled>Choisir un produit…</option>
            {products.map((p) => (
              <option key={p.id} value={p.id}>{p.brand} {p.name} · {n(p.quantity)} en stock</option>
            ))}
          </select>
        </Field>

        <Field label="Quantité" error={err('quantity')}>
          <input type="number" min="1" required inputMode="numeric" value={form.quantity} onChange={set('quantity')} />
        </Field>
        <Field
          label="Lot"
          error={err('lot')}
          hint={form.direction === 'out' ? 'Par défaut : le lot qui expire en premier' : 'Par défaut : le lot le plus récent'}
        >
          <select value={form.lot} onChange={set('lot')} disabled={!product}>
            <option value="">Automatique</option>
            {lots.map((l) => (
              <option key={l.id} value={l.id}>{l.lot_number} · {n(l.quantity)} u. · exp. {date(l.expiry_date)}</option>
            ))}
          </select>
        </Field>

        <Field label="Motif" error={err('reason')}>
          <select required value={form.reason} onChange={set('reason')}>
            <option value="" disabled>Choisir…</option>
            {ADJUSTMENT_REASONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </select>
        </Field>
        <Field label="Note" error={err('note')} hint={form.reason === 'other' ? 'Obligatoire : précisez le motif' : 'Facultatif'}>
          <input value={form.note} onChange={set('note')} required={form.reason === 'other'} maxLength={200} />
        </Field>
      </form>
    </Modal>
  )
}
