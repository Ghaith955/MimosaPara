import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { dateTime } from '../lib/format'
import { ErrorState, Field, Loader, useFetch, useToast, useFocusFirstError } from '../components/ui'

export default function Settings() {
  const toast = useToast()
  const { data, loading, error, reload } = useFetch(api.companySettings)
  const [form, setForm] = useState(null)
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  useFocusFirstError(errors, 'settings-form')

  useEffect(() => {
    if (data) setForm(data)
  }, [data])

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const err = (k) => errors[k]?.[0]

  async function save(e) {
    e.preventDefault()
    setSaving(true)
    setErrors({})
    try {
      const saved = await api.saveCompanySettings({
        name: form.name,
        address: form.address,
        phone: form.phone,
        matricule_fiscal: form.matricule_fiscal,
        loan_alert_days: Number(form.loan_alert_days),
        show_tva: form.show_tva,
        timbre_fiscal: form.timbre_fiscal,
      })
      setForm(saved)
      toast('Paramètres enregistrés')
    } catch (er) {
      setErrors(er.fields || {})
      toast(er.message, 'danger')
    } finally {
      setSaving(false)
    }
  }

  if (loading && !data) return <Loader />
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!form) return null

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Paramètres</h1>
          <p className="pagehead__sub">Coordonnées imprimées sur les factures et règles des prêts</p>
        </div>
      </header>

      <article className="card settings">
        <form id="settings-form" className="form" onSubmit={save} autoComplete="off">
          <h2 className="settings__title field--span2">Société</h2>
          <Field label="Nom de la société" error={err('name')} span={2}>
            <input required value={form.name} onChange={set('name')} maxLength={120} />
          </Field>
          <Field label="Adresse" error={err('address')} span={2}>
            <input value={form.address} onChange={set('address')} maxLength={200} placeholder="Rue, ville…" />
          </Field>
          <Field label="Téléphone" error={err('phone')}>
            <input type="tel" inputMode="tel" value={form.phone} onChange={set('phone')} maxLength={30} />
          </Field>
          <Field label="Matricule fiscal" error={err('matricule_fiscal')} hint="Avec ou sans barres. Ex. 0000120/H/P/M/000">
            <input value={form.matricule_fiscal} onChange={set('matricule_fiscal')} spellCheck={false} maxLength={24} placeholder="0000120/H/P/M/000…" />
          </Field>

          <h2 className="settings__title field--span2">Factures</h2>
          <label className="checkline field--span2">
            <input type="checkbox" checked={form.show_tva} onChange={(e) => setForm((f) => ({ ...f, show_tva: e.target.checked }))} />
            <span>
              <strong>Afficher la TVA sur les factures</strong>
              <small className="muted">Décoché : seulement les prix et le total TTC (ni colonne TVA, ni total HT, ni TVA dans le QR code).</small>
            </span>
          </label>

          <h2 className="settings__title field--span2">Factures fournisseurs</h2>
          <Field label="Timbre fiscal (DT)" error={err('timbre_fiscal')} hint="Ajouté à chaque facture fournisseur, jamais aux bons de livraison. À mettre à jour si la loi de finances change.">
            <input type="number" min="0" step="0.001" inputMode="decimal" value={form.timbre_fiscal} onChange={set('timbre_fiscal')} />
          </Field>

          <h2 className="settings__title field--span2">Prêts entre parapharmacies</h2>
          <Field label="Alerte après (jours)" error={err('loan_alert_days')} hint="Un prêt ou emprunt ouvert plus longtemps est signalé">
            <input type="number" min="1" max="365" inputMode="numeric" value={form.loan_alert_days} onChange={set('loan_alert_days')} />
          </Field>

          <div className="settings__foot field--span2">
            <span className="muted small">Dernière modification : {dateTime(form.updated_at)}</span>
            <button className="btn btn--primary" disabled={saving}>{saving ? 'Enregistrement…' : 'Enregistrer'}</button>
          </div>
        </form>
      </article>
    </div>
  )
}
