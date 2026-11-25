import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, Building2, Phone, Plus } from 'lucide-react'
import { api } from '../lib/api'
import { n, date } from '../lib/format'
import { Badge, Empty, ErrorState, Field, Loader, Modal, useFetch, useToast, useFocusFirstError } from '../components/ui'

export default function Partners() {
  const { data, loading, error, reload } = useFetch(api.partnerBalances)
  const { data: partners, reload: reloadPartners } = useFetch(api.partners)
  const [editing, setEditing] = useState(null)
  const full = (id) => partners?.find((p) => p.id === id) || { id }

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Partenaires</h1>
          <p className="pagehead__sub">
            Parapharmacies avec qui nous nous prêtons des produits
            {data ? ` · alerte au-delà de ${data.alert_days} jours` : ''}
          </p>
        </div>
        <div className="pagehead__actions">
          <button className="btn" onClick={() => setEditing({})}>
            <Plus size={17} /> Nouvelle parapharmacie
          </button>
          <Link className="btn btn--primary" to="/prets/nouveau">
            <Plus size={17} /> Nouveau prêt / emprunt
          </Link>
        </div>
      </header>

      {loading && !data ? (
        <Loader />
      ) : error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : data.partners.length === 0 ? (
        <article className="card">
          <Empty icon={Building2} title="Aucune parapharmacie partenaire" action={<button className="btn btn--primary" onClick={() => setEditing({})}>Ajouter une parapharmacie</button>}>
            Ajoutez les parapharmacies voisines avec qui vous échangez des produits.
          </Empty>
        </article>
      ) : (
        <div className="partners">
          {data.partners.map((row) => (
            <article key={row.partner.id} className={`card partner ${row.overdue ? 'partner--late' : ''}`}>
              <header className="partner__head">
                <div>
                  <h2>{row.partner.name}</h2>
                  <p className="muted small">
                    {[row.partner.contact_name, row.partner.phone].filter(Boolean).join(' · ') || 'Aucun contact enregistré'}
                  </p>
                </div>
                <div className="partner__actions">
                  {row.partner.phone && (
                    <a className="iconbtn" href={`tel:${row.partner.phone.replace(/\s/g, '')}`} aria-label={`Appeler ${row.partner.name}`} title="Appeler">
                      <Phone size={16} />
                    </a>
                  )}
                  <button className="btn btn--ghost btn--small" onClick={() => setEditing(full(row.partner.id))}>Modifier</button>
                </div>
              </header>

              {row.overdue > 0 && (
                <p className="partner__alert" role="status">
                  <AlertTriangle size={16} /> {row.overdue} prêt{row.overdue > 1 ? 's' : ''} ouvert{row.overdue > 1 ? 's' : ''} depuis plus de {data.alert_days} jours
                </p>
              )}

              <div className="partner__balance">
                <Owed title="Elle nous doit" items={row.they_owe} empty="Rien" />
                <Owed title="Nous lui devons" items={row.we_owe} empty="Rien" />
              </div>

              {row.open_loans.length > 0 && (
                <ul className="partner__loans" aria-label="Prêts en cours">
                  {row.open_loans.map((l) => (
                    <li key={l.id} className={l.overdue ? 'is-late' : ''}>
                      <Link to={`/prets/${l.id}`} className="invnum num">{l.number}</Link>
                      <span className="muted">{l.direction === 'OUT' ? 'Prêt' : 'Emprunt'} du {date(l.date)}</span>
                      <span className="num">{n(l.pending_units)} u. en attente</span>
                      {l.overdue ? <Badge tone="danger">{l.days_open} j</Badge> : <span className="muted small num">{l.days_open} j</span>}
                    </li>
                  ))}
                </ul>
              )}
            </article>
          ))}
        </div>
      )}

      {editing && (
        <PartnerEditor
          partner={editing}
          onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); reload(); reloadPartners() }}
        />
      )}
    </div>
  )
}

function Owed({ title, items, empty }) {
  return (
    <section className="owed">
      <h3>{title}</h3>
      {items.length === 0 ? (
        <p className="muted small">{empty}</p>
      ) : (
        <ul>
          {items.map((it) => (
            <li key={it.product}>
              <span>{it.brand} {it.name}</span>
              <strong className="num">{n(it.quantity)}</strong>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function PartnerEditor({ partner, onClose, onSaved }) {
  const toast = useToast()
  const [form, setForm] = useState({ name: '', contact_name: '', phone: '', address: '', matricule_fiscal: '', ...partner })
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const err = (k) => errors[k]?.[0]
  useFocusFirstError(errors, 'partner-form')

  async function save(e) {
    e.preventDefault()
    setSaving(true)
    setErrors({})
    try {
      const saved = await api.savePartner({
        id: form.id, name: form.name, contact_name: form.contact_name, phone: form.phone,
        address: form.address, matricule_fiscal: form.matricule_fiscal,
      })
      toast(form.id ? 'Parapharmacie enregistrée' : `${saved.name} ajoutée`)
      onSaved(saved)
    } catch (er) {
      setErrors(er.fields || {})
      toast(er.message, 'danger')
      setSaving(false)
    }
  }

  return (
    <Modal
      title={form.id ? form.name : 'Nouvelle parapharmacie'}
      onClose={onClose}
      footer={
        <>
          <span className="spacer" />
          <button type="button" className="btn btn--ghost" onClick={onClose}>Annuler</button>
          <button className="btn btn--primary" form="partner-form" disabled={saving}>{saving ? 'Enregistrement…' : 'Enregistrer'}</button>
        </>
      }
    >
      <form id="partner-form" className="form" onSubmit={save} autoComplete="off">
        <Field label="Nom" error={err('name')} span={2}><input required value={form.name} onChange={set('name')} maxLength={120} /></Field>
        <Field label="Personne à contacter" error={err('contact_name')}><input value={form.contact_name} onChange={set('contact_name')} maxLength={120} /></Field>
        <Field label="Téléphone" error={err('phone')}><input type="tel" inputMode="tel" value={form.phone} onChange={set('phone')} maxLength={30} /></Field>
        <Field label="Adresse" error={err('address')} span={2}><input value={form.address} onChange={set('address')} maxLength={200} /></Field>
        <Field label="Matricule fiscal" error={err('matricule_fiscal')} hint="Facultatif. Ex. 0000120/H/P/M/000" span={2}>
          <input value={form.matricule_fiscal} onChange={set('matricule_fiscal')} spellCheck={false} maxLength={24} />
        </Field>
      </form>
    </Modal>
  )
}
