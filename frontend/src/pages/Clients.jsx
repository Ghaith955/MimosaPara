import { useState } from 'react'
import { Plus, Search, UsersRound } from 'lucide-react'
import { api } from '../lib/api'
import { date, n } from '../lib/format'
import { Empty, ErrorState, Field, Loader, Modal, useFetch, useToast, useFocusFirstError } from '../components/ui'

export default function Clients() {
  const [q, setQ] = useState('')
  const [editing, setEditing] = useState(null)
  const { data, loading, error, reload } = useFetch(() => api.clients({ q }), [q])

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Clients</h1>
          <p className="pagehead__sub">Fiches clients des factures, numérotées automatiquement</p>
        </div>
        <div className="pagehead__actions">
          <button className="btn btn--primary" onClick={() => setEditing({})}>
            <Plus size={17} /> Nouveau client
          </button>
        </div>
      </header>

      <div className="toolbar">
        <label className="search search--inline">
          <Search size={16} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Nom, n° client ou matricule…" aria-label="Rechercher un client" autoComplete="off" />
        </label>
      </div>

      <article className="card card--flush">
        {loading && !data ? (
          <Loader />
        ) : error ? (
          <ErrorState error={error} onRetry={reload} />
        ) : data.length === 0 ? (
          <Empty icon={UsersRound} title={q ? 'Aucun client ne correspond' : 'Aucun client pour l’instant'}>
            {q ? 'Essayez un autre nom ou numéro.' : 'Les clients se créent ici ou directement depuis une nouvelle facture.'}
          </Empty>
        ) : (
          <div className="tablewrap">
            <table className="table">
              <thead>
                <tr>
                  <th>N° client</th>
                  <th>Nom complet</th>
                  <th>Matricule fiscal</th>
                  <th className="right">Factures</th>
                  <th>Créé le</th>
                  <th><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {data.map((c) => (
                  <tr key={c.id}>
                    <td className="num nowrap"><strong>{c.number}</strong></td>
                    <td>{c.full_name}</td>
                    <td className="num nowrap">{c.matricule_fiscal || <span className="muted">—</span>}</td>
                    <td className="right num">{n(c.invoice_count)}</td>
                    <td className="muted nowrap">{date(c.created_at)}</td>
                    <td className="right">
                      <button className="btn btn--ghost btn--small" onClick={() => setEditing(c)}>Modifier</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>

      {editing && (
        <ClientEditor client={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload() }} />
      )}
    </div>
  )
}

export function ClientEditor({ client, onClose, onSaved }) {
  const toast = useToast()
  const [form, setForm] = useState({ first_name: '', last_name: '', matricule_fiscal: '', ...client })
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const err = (k) => errors[k]?.[0]
  useFocusFirstError(errors, 'client-form')

  async function save(e) {
    e.preventDefault()
    setSaving(true)
    setErrors({})
    try {
      const saved = await api.saveClient({
        id: form.id,
        first_name: form.first_name,
        last_name: form.last_name,
        matricule_fiscal: form.matricule_fiscal,
      })
      toast(form.id ? 'Client enregistré' : `Client ${saved.number} créé`)
      onSaved(saved)
    } catch (er) {
      setErrors(er.fields || {})
      toast(er.message, 'danger')
      setSaving(false)
    }
  }

  return (
    <Modal
      title={form.id ? `${form.number} · ${form.full_name}` : 'Nouveau client'}
      onClose={onClose}
      footer={
        <>
          <span className="spacer" />
          <button type="button" className="btn btn--ghost" onClick={onClose}>Annuler</button>
          <button className="btn btn--primary" form="client-form" disabled={saving}>
            {saving ? 'Enregistrement…' : form.id ? 'Enregistrer' : 'Créer le client'}
          </button>
        </>
      }
    >
      <form id="client-form" className="form" onSubmit={save} autoComplete="off">
        <Field label="Prénom" error={err('first_name')}>
          <input required value={form.first_name} onChange={set('first_name')} maxLength={80} />
        </Field>
        <Field label="Nom" error={err('last_name')}>
          <input required value={form.last_name} onChange={set('last_name')} maxLength={80} />
        </Field>
        <Field
          label="Matricule fiscal"
          error={err('matricule_fiscal')}
          hint="Facultatif, pour les clients professionnels. Ex. 0000120/H/P/M/000"
          span={2}
        >
          <input value={form.matricule_fiscal} onChange={set('matricule_fiscal')} spellCheck={false} maxLength={24} placeholder="0000120/H/P/M/000…" />
        </Field>
      </form>
    </Modal>
  )
}
