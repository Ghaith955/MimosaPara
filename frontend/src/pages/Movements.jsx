import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDownToLine, ArrowUpFromLine, Download, Handshake, History, SlidersHorizontal, X } from 'lucide-react'
import { api } from '../lib/api'
import { n, price, dateTime } from '../lib/format'
import { documentPath } from '../lib/stock'
import { Empty, ErrorState, Loader, useFetch } from '../components/ui'
import { useUser } from '../lib/user'

const EMPTY_FILTERS = { date_from: '', date_to: '', type: '', product: '', partner: '', user: '', q: '' }

function rowKind(m) {
  if (m.type === 'ADJUSTMENT') return { tone: 'adjust', Icon: SlidersHorizontal }
  if (m.type.startsWith('LOAN')) return { tone: m.quantity > 0 ? 'in' : 'out', Icon: Handshake }
  return m.quantity > 0 ? { tone: 'in', Icon: ArrowDownToLine } : { tone: 'out', Icon: ArrowUpFromLine }
}

export default function Movements({ onNewMovement, refreshKey }) {
  const { isAdmin } = useUser()
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const { data: facets } = useFetch(api.movementFacets)
  const { data: products } = useFetch(() => api.products(), [])
  const { data, loading, error, reload } = useFetch(() => api.movements({ ...filters, limit: 300 }), [filters, refreshKey])
  const set = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value }))
  const active = Object.values(filters).some(Boolean)

  // Regroupe par jour pour une lecture façon registre
  const days = useMemo(() => {
    const out = []
    for (const m of data || []) {
      const key = new Date(m.created_at).toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
      if (!out.length || out[out.length - 1].key !== key) out.push({ key, items: [] })
      out[out.length - 1].items.push(m)
    }
    return out
  }, [data])

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Mouvements</h1>
          <p className="pagehead__sub">Registre complet : réceptions, ventes, prêts, retours et ajustements</p>
        </div>
        <div className="pagehead__actions">
          <a className="btn" href={api.movementsExportUrl(filters)} download>
            <Download size={17} /> Exporter en CSV
          </a>
          {isAdmin && (
            <button className="btn btn--primary" onClick={() => onNewMovement()}>
              <SlidersHorizontal size={17} /> Ajuster le stock
            </button>
          )}
        </div>
      </header>

      <div className="card filters" role="search" aria-label="Filtrer les mouvements">
        <label className="filter">
          <span>Du</span>
          <input type="date" value={filters.date_from} max={filters.date_to || undefined} onChange={set('date_from')} />
        </label>
        <label className="filter">
          <span>Au</span>
          <input type="date" value={filters.date_to} min={filters.date_from || undefined} onChange={set('date_to')} />
        </label>
        <label className="filter">
          <span>Type</span>
          <select value={filters.type} onChange={set('type')}>
            <option value="">Tous</option>
            {facets?.types.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
        </label>
        <label className="filter filter--wide">
          <span>Produit</span>
          <select value={filters.product} onChange={set('product')}>
            <option value="">Tous</option>
            {products?.map((p) => <option key={p.id} value={p.id}>{p.brand} {p.name}</option>)}
          </select>
        </label>
        <label className="filter">
          <span>Partenaire</span>
          <select value={filters.partner} onChange={set('partner')}>
            <option value="">Tous</option>
            {facets?.partners.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label className="filter">
          <span>Utilisateur</span>
          <select value={filters.user} onChange={set('user')}>
            <option value="">Tous</option>
            {facets?.users.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </select>
        </label>
        {active && (
          <button type="button" className="btn btn--ghost btn--small filters__reset" onClick={() => setFilters(EMPTY_FILTERS)}>
            <X size={15} /> Effacer
          </button>
        )}
      </div>

      {loading && !data ? (
        <Loader />
      ) : error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : days.length === 0 ? (
        <article className="card">
          <Empty icon={History} title={active ? 'Aucun mouvement pour ces filtres' : 'Aucun mouvement'}>
            {active ? 'Élargissez la période ou retirez un filtre.' : 'Les ventes, réceptions et prêts apparaîtront ici.'}
          </Empty>
        </article>
      ) : (
        <div className="ledger">
          {days.map((d) => (
            <section key={d.key} className="card card--flush">
              <h2 className="ledger__day">{d.key}</h2>
              <ul>
                {d.items.map((m) => {
                  const { tone, Icon } = rowKind(m)
                  const path = documentPath(m.document)
                  const details = [
                    m.product_brand,
                    m.lot_label && `lot ${m.lot_label}`,
                    m.partner_name,
                    m.user_name && `par ${m.user_name}`,
                  ].filter(Boolean).join(' · ')
                  return (
                    <li key={m.id} className={`ledger__row ledger__row--${tone}`}>
                      <span className="ledger__icon"><Icon size={16} /></span>
                      <span className="ledger__prod">
                        <strong>{m.product_name}</strong>
                        <small>{details}{m.note ? ` · ${m.note}` : ''}</small>
                      </span>
                      <span className="ledger__reason">
                        {m.type_label}
                        {m.reason_label ? ` · ${m.reason_label}` : ''}
                        {path && <> · <Link to={path} className="textlink">{m.document.number}</Link></>}
                      </span>
                      <span className="ledger__time muted">{dateTime(m.created_at).split(' ').pop()}</span>
                      <span className="ledger__amount num muted">{Number(m.unit_price) ? price(m.unit_price * Math.abs(m.quantity)) : ''}</span>
                      <strong className="ledger__qty num">{m.quantity > 0 ? '+' : '−'}{n(Math.abs(m.quantity))}</strong>
                    </li>
                  )
                })}
              </ul>
            </section>
          ))}
        </div>
      )}
    </div>
  )
}
