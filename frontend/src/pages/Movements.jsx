import { useState } from 'react'
import { Plus, ArrowDownToLine, ArrowUpFromLine, SlidersHorizontal, History } from 'lucide-react'
import { api } from '../lib/api'
import { n, price, dateTime } from '../lib/format'
import { Empty, ErrorState, Loader, useFetch } from '../components/ui'

const FILTERS = [
  { key: '', label: 'Tous' },
  { key: 'in', label: 'Entrées' },
  { key: 'out', label: 'Sorties' },
  { key: 'adjust', label: 'Ajustements' },
]
const ICON = { in: ArrowDownToLine, out: ArrowUpFromLine, adjust: SlidersHorizontal }

export default function Movements({ onNewMovement, refreshKey }) {
  const [type, setType] = useState('')
  const [q, setQ] = useState('')
  const { data, loading, error, reload } = useFetch(() => api.movements({ type, q, limit: 150 }), [type, q, refreshKey])

  // Regroupe par jour pour une lecture façon registre
  const days = []
  for (const m of data || []) {
    const key = new Date(m.created_at).toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' })
    if (!days.length || days[days.length - 1].key !== key) days.push({ key, items: [] })
    days[days.length - 1].items.push(m)
  }

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Mouvements</h1>
          <p className="pagehead__sub">Registre des entrées, sorties et corrections d’inventaire</p>
        </div>
        <div className="pagehead__actions">
          <button className="btn btn--primary" onClick={() => onNewMovement()}>
            <Plus size={17} /> Nouveau mouvement
          </button>
        </div>
      </header>

      <div className="toolbar">
        <label className="search search--inline">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filtrer par produit ou marque" aria-label="Filtrer les mouvements" />
        </label>
        <div className="segmented" role="tablist">
          {FILTERS.map((f) => (
            <button key={f.key} role="tab" aria-selected={type === f.key} className={type === f.key ? 'is-on' : ''} onClick={() => setType(f.key)}>
              {f.label}
            </button>
          ))}
        </div>
      </div>

      {loading && !data ? (
        <Loader />
      ) : error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : days.length === 0 ? (
        <article className="card">
          <Empty icon={History} title="Aucun mouvement" action={<button className="btn btn--primary" onClick={() => onNewMovement()}>Enregistrer un mouvement</button>}>
            Les réceptions et ventes enregistrées apparaîtront ici.
          </Empty>
        </article>
      ) : (
        <div className="ledger">
          {days.map((d) => (
            <section key={d.key} className="card card--flush">
              <h2 className="ledger__day">{d.key}</h2>
              <ul>
                {d.items.map((m) => {
                  const Icon = ICON[m.type]
                  const sign = m.type === 'in' ? '+' : m.type === 'out' ? '−' : m.quantity >= 0 ? '+' : '−'
                  return (
                    <li key={m.id} className={`ledger__row ledger__row--${m.type}`}>
                      <span className="ledger__icon"><Icon size={16} /></span>
                      <span className="ledger__prod">
                        <strong>{m.product_name}</strong>
                        <small>{m.product_brand}{m.lot_label ? ` · lot ${m.lot_label}` : ''}{m.note ? ` · ${m.note}` : ''}</small>
                      </span>
                      <span className="ledger__reason">{m.reason_label}</span>
                      <span className="ledger__time muted">{dateTime(m.created_at).split(' ').pop()}</span>
                      <span className="ledger__amount num muted">{Number(m.unit_price) ? price(m.unit_price * Math.abs(m.quantity)) : ''}</span>
                      <strong className="ledger__qty num">{sign}{n(Math.abs(m.quantity))}</strong>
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
