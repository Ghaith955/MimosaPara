import { useState } from 'react'
import { ScrollText, X } from 'lucide-react'
import { api } from '../lib/api'
import { dateTime } from '../lib/format'
import { Empty, ErrorState, Loader, useFetch } from '../components/ui'

const ACTIONS = [
  ['price_change', 'Changement de prix'],
  ['receipt_validated', 'Réception validée'],
  ['loan_created', 'Prêt ou emprunt'],
  ['loan_return', 'Retour de prêt'],
  ['adjustment', 'Ajustement de stock'],
  ['user_created', 'Compte créé'],
  ['user_changed', 'Compte modifié'],
  ['settings_changed', 'Paramètres modifiés'],
  ['invoice_cancelled', 'Facture annulée'],
  ['product_archived', 'Produit archivé'],
  ['category_changed', 'Catégorie ajoutée ou modifiée'],
  ['supplier_invoice', 'Facture fournisseur'],
]

// Noms lisibles des champs enregistrés dans le journal
const FIELDS = {
  sale_price: 'Prix de vente', purchase_price: 'Prix d’achat', stock: 'Stock', reason: 'Motif', note: 'Note',
  status: 'État', supplier: 'Fournisseur', units: 'Unités', lines: 'Lignes', direction: 'Sens', partner: 'Parapharmacie',
  products: 'Produits', returned: 'Rendus', role: 'Rôle', is_active: 'Actif', first_name: 'Prénom', last_name: 'Nom',
  password: 'Mot de passe', name: 'Nom', address: 'Adresse', phone: 'Téléphone', matricule_fiscal: 'Matricule fiscal',
  loan_alert_days: 'Alerte prêts (jours)', total_ttc: 'Total TTC',
  paper_total: 'Net à payer du papier', client: 'Client', computed_total: 'Total calculé (TTC)', gap: 'Écart', receipts: 'Bons de livraison',
  doc_type: 'Type', timbre_fiscal: 'Timbre fiscal',
}
const VALUES = {
  DRAFT: 'Brouillon', VALIDATED: 'Validé', OPEN: 'En cours', PARTIALLY_RETURNED: 'Rendu en partie', CLOSED: 'Soldé',
  admin: 'Administrateur', vendeuse: 'Vendeuse', true: 'Oui', false: 'Non',
}

function show(v) {
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'object') return Object.entries(v).map(([k, x]) => `${k} : ${x}`).join(', ')
  return VALUES[String(v)] ?? String(v)
}

function Changes({ changes }) {
  const entries = Object.entries(changes || {})
  if (!entries.length) return <span className="muted">—</span>
  return (
    <ul className="auditchanges">
      {entries.map(([field, value]) => (
        <li key={field}>
          <span className="muted">{FIELDS[field] || field} :</span>{' '}
          {Array.isArray(value) && value.length === 2 ? (
            <><span className="num">{show(value[0])}</span> → <strong className="num">{show(value[1])}</strong></>
          ) : (
            <strong>{show(value)}</strong>
          )}
        </li>
      ))}
    </ul>
  )
}

const EMPTY = { action: '', date_from: '', date_to: '', q: '' }

export default function Audit() {
  const [filters, setFilters] = useState(EMPTY)
  const { data, loading, error, reload } = useFetch(() => api.audit(filters), [filters])
  const set = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value }))
  const active = Object.values(filters).some(Boolean)

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Journal d’audit</h1>
          <p className="pagehead__sub">Qui a changé quoi et quand : prix, réceptions, prêts, ajustements, comptes, paramètres</p>
        </div>
      </header>

      <div className="card filters" role="search" aria-label="Filtrer le journal">
        <label className="filter filter--wide">
          <span>Action</span>
          <select value={filters.action} onChange={set('action')}>
            <option value="">Toutes</option>
            {ACTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label className="filter"><span>Du</span><input type="date" value={filters.date_from} onChange={set('date_from')} /></label>
        <label className="filter"><span>Au</span><input type="date" value={filters.date_to} onChange={set('date_to')} /></label>
        <label className="filter filter--wide"><span>Objet</span><input value={filters.q} onChange={set('q')} placeholder="Produit, n° de bon, compte…" /></label>
        {active && (
          <button type="button" className="btn btn--ghost btn--small filters__reset" onClick={() => setFilters(EMPTY)}><X size={15} /> Effacer</button>
        )}
      </div>

      <article className="card card--flush">
        {loading && !data ? (
          <Loader />
        ) : error ? (
          <ErrorState error={error} onRetry={reload} />
        ) : data.length === 0 ? (
          <Empty icon={ScrollText} title="Aucune entrée">Les changements sensibles apparaîtront ici dès qu’ils auront lieu.</Empty>
        ) : (
          <div className="tablewrap">
            <table className="table">
              <thead>
                <tr><th>Date</th><th>Utilisateur</th><th>Action</th><th>Objet</th><th>Changement</th></tr>
              </thead>
              <tbody>
                {data.map((row) => (
                  <tr key={row.id}>
                    <td className="nowrap muted">{dateTime(row.created_at)}</td>
                    <td className="nowrap">{row.user_name}</td>
                    <td className="nowrap">{row.action_label}</td>
                    <td>{row.label}</td>
                    <td><Changes changes={row.changes} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>
    </div>
  )
}
