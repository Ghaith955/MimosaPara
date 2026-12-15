import { useState } from 'react'
import { Plus, Phone, Mail, MapPin, Clock, Truck } from 'lucide-react'
import { api } from '../lib/api'
import { Empty, ErrorState, Field, Loader, Modal, useFetch, useToast, useFocusFirstError } from '../components/ui'

export default function Suppliers() {
  const { data, loading, error, reload } = useFetch(api.suppliers)
  const [editing, setEditing] = useState(null)

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Fournisseurs</h1>
          <p className="pagehead__sub">Distributeurs et grossistes de la parapharmacie</p>
        </div>
        <div className="pagehead__actions">
          <button className="btn btn--primary" onClick={() => setEditing({})}>
            <Plus size={17} /> Ajouter un fournisseur
          </button>
        </div>
      </header>

      {loading && !data ? (
        <Loader />
      ) : error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : data.length === 0 ? (
        <article className="card">
          <Empty icon={Truck} title="Aucun fournisseur" action={<button className="btn btn--primary" onClick={() => setEditing({})}>Ajouter un fournisseur</button>} />
        </article>
      ) : (
        <div className="suppliers">
          {data.map((s) => (
            <article key={s.id} className="card supplier">
              <header>
                <h2>{s.code && <span className="supplier__code">{s.code}</span>}{s.name}</h2>
                <span className="supplier__count">{s.product_count} produit{s.product_count > 1 ? 's' : ''}</span>
              </header>
              <ul>
                {s.contact_name && <li><strong>{s.contact_name}</strong></li>}
                {s.phone && <li><Phone size={15} /> <a href={`tel:${s.phone.replace(/\s/g, '')}`}>{s.phone}</a></li>}
                {s.email && <li><Mail size={15} /> <a href={`mailto:${s.email}`}>{s.email}</a></li>}
                {s.city && <li><MapPin size={15} /> {s.city}</li>}
                <li><Clock size={15} /> Livraison sous {s.lead_time_days} jour{s.lead_time_days > 1 ? 's' : ''}</li>
              </ul>
              <button className="btn btn--ghost btn--small" onClick={() => setEditing(s)}>Modifier</button>
            </article>
          ))}
        </div>
      )}

      {editing && <SupplierEditor supplier={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload() }} />}
    </div>
  )
}

function SupplierEditor({ supplier, onClose, onSaved }) {
  const toast = useToast()
  const [form, setForm] = useState({ code: '', name: '', contact_name: '', phone: '', email: '', city: '', lead_time_days: 3, ...supplier })
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const err = (k) => errors[k]?.[0]
  useFocusFirstError(errors, 'sup-form')

  async function save(e) {
    e.preventDefault()
    setSaving(true)
    setErrors({})
    try {
      await api.saveSupplier(form)
      toast(supplier.id ? 'Fournisseur enregistré' : 'Fournisseur ajouté')
      onSaved()
    } catch (er) {
      setErrors(er.fields || {})
      toast(er.message, 'danger')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal
      title={supplier.id ? supplier.name : 'Nouveau fournisseur'}
      onClose={onClose}
      footer={
        <>
          <span className="spacer" />
          <button type="button" className="btn btn--ghost" onClick={onClose}>Annuler</button>
          <button className="btn btn--primary" form="sup-form" disabled={saving}>
            {saving ? 'Enregistrement…' : supplier.id ? 'Enregistrer' : 'Ajouter le fournisseur'}
          </button>
        </>
      }
    >
      <form id="sup-form" className="form" onSubmit={save} autoComplete="off">
        <Field label="Code" error={err('code')} hint="Court, ex. CNP : se tape à la saisie des réceptions">
          <input className="recv__code" value={form.code || ''} maxLength={12} onChange={(e) => setForm((f) => ({ ...f, code: e.target.value.toUpperCase() }))} spellCheck={false} />
        </Field>
        <Field label="Raison sociale" error={err('name')}><input required value={form.name} onChange={set('name')} /></Field>
        <Field label="Contact" error={err('contact_name')}><input value={form.contact_name} onChange={set('contact_name')} /></Field>
        <Field label="Téléphone" error={err('phone')}><input type="tel" inputMode="tel" value={form.phone} onChange={set('phone')} placeholder="Ex. 71 234 567…" /></Field>
        <Field label="E-mail" error={err('email')}><input type="email" spellCheck={false} value={form.email} onChange={set('email')} /></Field>
        <Field label="Ville" error={err('city')}><input value={form.city} onChange={set('city')} /></Field>
        <Field label="Délai de livraison (jours)" error={err('lead_time_days')}><input type="number" min="0" value={form.lead_time_days} onChange={set('lead_time_days')} /></Field>
      </form>
    </Modal>
  )
}
