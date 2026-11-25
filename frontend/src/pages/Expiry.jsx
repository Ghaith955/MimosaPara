import { CalendarCheck } from 'lucide-react'
import { api } from '../lib/api'
import { n, date } from '../lib/format'
import { Empty, ErrorState, Loader, useFetch } from '../components/ui'
import { useUser } from '../lib/user'

const BUCKETS = [
  { key: 'expired', title: 'Périmés', note: 'À retirer du rayon et sortir du stock', test: (d) => d < 0, tone: 'danger' },
  { key: 'm1', title: 'Moins de 30 jours', note: 'Retour fournisseur ou promotion immédiate', test: (d) => d <= 30, tone: 'danger' },
  { key: 'm3', title: '30 à 90 jours', note: 'Mettre en avant en caisse', test: (d) => d <= 90, tone: 'warn' },
  { key: 'm6', title: '3 à 6 mois', note: 'À surveiller', test: (d) => d <= 180, tone: 'ok' },
]

export default function Expiry({ onNewMovement, refreshKey }) {
  const { isAdmin } = useUser()
  const { data, loading, error, reload } = useFetch(() => api.lots({ within: 180 }), [refreshKey])
  if (loading && !data) return <Loader />
  if (error) return <ErrorState error={error} onRetry={reload} />

  const groups = BUCKETS.map((b) => ({ ...b, lots: [] }))
  for (const lot of data) {
    const g = groups.find((b) => b.test(lot.days_left))
    if (g) g.lots.push(lot)
  }

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Péremptions</h1>
          <p className="pagehead__sub">Lots en stock qui expirent dans les 6 prochains mois</p>
        </div>
      </header>

      {data.length === 0 ? (
        <article className="card">
          <Empty icon={CalendarCheck} title="Aucun lot proche de sa date">Aucun lot en stock n’expire dans les 6 prochains mois.</Empty>
        </article>
      ) : (
        <div className="timeline">
          {groups.filter((g) => g.lots.length).map((g) => (
            <section key={g.key} className={`timeline__group timeline__group--${g.tone}`}>
              <header>
                <h2>{g.title}</h2>
                <p>{g.note} · {g.lots.length} lot{g.lots.length > 1 ? 's' : ''}</p>
              </header>
              <div className="lotgrid">
                {g.lots.map((l) => (
                  <article key={l.id} className="lotcard card">
                    <div className="lotcard__days">
                      <strong className="num">{Math.abs(l.days_left)}</strong>
                      <small>{l.days_left < 0 ? 'jours de retard' : 'jours restants'}</small>
                    </div>
                    <div className="lotcard__info">
                      <strong>{l.product_name}</strong>
                      <small>{l.product_brand} · lot {l.lot_number}</small>
                      <small>Expire le {date(l.expiry_date)} · {n(l.quantity)} u.</small>
                    </div>
                    {isAdmin && (g.key === 'expired' || g.key === 'm1') ? (
                      <button
                        className="btn btn--small"
                        onClick={() => onNewMovement({ direction: 'out', reason: 'expired', product: l.product, lot: l.id, quantity: l.quantity })}
                      >
                        Sortir du stock
                      </button>
                    ) : null}
                  </article>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  )
}
