import { Link } from 'react-router-dom'
import { TrendingUp, TrendingDown, Plus, PackageOpen } from 'lucide-react'
import { api } from '../lib/api'
import { n, dt, pct } from '../lib/format'
import Blister, { toSegments } from '../components/Blister'
import { FlowBars, RevenueLine, CategoryStack } from '../components/Charts'
import { Badge, Brand, Loader, ErrorState, Empty, useFetch } from '../components/ui'
import { useUser } from '../lib/user'

const PRIORITY = { high: ['danger', 'Urgent'], medium: ['warn', 'À prévoir'], low: ['ok', 'Faible'] }

export default function Dashboard({ onNewMovement }) {
  const { isAdmin } = useUser()
  const { data, loading, error, reload } = useFetch(api.dashboard)
  if (loading && !data) return <Loader variant="page" />
  if (error) return <ErrorState error={error} onRetry={reload} />

  const { kpis, monthly, revenue_trend: trend, attention, reorder, categories, top_products } = data
  const today = new Date().toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
  const healthSegs = toSegments(
    [
      { count: kpis.healthy, tone: 'ok' },
      { count: kpis.low, tone: 'warn' },
      { count: kpis.out, tone: 'danger' },
    ],
    30,
  )
  const expirySegs = [
    { count: kpis.expired_lots, tone: 'danger' },
    { count: kpis.expiring_lots - kpis.expired_lots, tone: 'warn' },
  ]
  const totalIn = monthly.reduce((s, m) => s + m.in, 0)
  const totalOut = monthly.reduce((s, m) => s + m.out, 0)
  const up = (trend?.change ?? 0) >= 0
  const money = data.financials // valeurs et chiffre d'affaires : vue admin seulement

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Tableau de bord</h1>
          <p className="pagehead__sub">Stock de la parapharmacie au {today}</p>
        </div>
        <div className="pagehead__actions">
          <Link to="/produits" className="btn btn--ghost">
            Voir les produits
          </Link>
          {isAdmin ? (
            <button className="btn btn--primary" onClick={() => onNewMovement()}>
              <Plus size={17} /> Ajuster le stock
            </button>
          ) : (
            <Link to="/factures/nouvelle" className="btn btn--primary">
              <Plus size={17} /> Nouvelle facture
            </Link>
          )}
        </div>
      </header>

      <section className={`grid grid--kpi ${money ? '' : 'grid--kpi2'}`}>
        <article className="card kpi">
          <h2 className="card__title">Disponibilité des produits</h2>
          <div className="kpi__body">
            <div>
              <div className="kpi__value">{pct(kpis.availability)}</div>
              <p className="kpi__caption">des références sont en rayon</p>
            </div>
            <dl className="kpi__legend">
              <div>
                <dt><b className="dot dot--ok" />{n(kpis.healthy)}</dt>
                <dd>En stock</dd>
              </div>
              <div>
                <dt><b className="dot dot--warn" />{n(kpis.low)}</dt>
                <dd>Stock bas</dd>
              </div>
              <div>
                <dt><b className="dot dot--danger" />{n(kpis.out)}</dt>
                <dd>Rupture</dd>
              </div>
            </dl>
          </div>
          <Blister segments={healthSegs} cells={30} columns={15} label={`${kpis.healthy} produits en stock, ${kpis.low} en stock bas, ${kpis.out} en rupture`} />
        </article>

        {money && <article className="card kpi">
          <h2 className="card__title">Valeur du stock</h2>
          <div className="kpi__body">
            <div>
              <div className="kpi__value">{dt(kpis.stock_value)}</div>
              <p className="kpi__caption">au prix d'achat · {n(kpis.units)} unités</p>
            </div>
            <dl className="kpi__legend">
              <div>
                <dt>{dt(kpis.retail_value)}</dt>
                <dd>Valeur de vente</dd>
              </div>
              <div>
                <dt>{pct(kpis.retail_value ? (100 * (kpis.retail_value - kpis.stock_value)) / kpis.retail_value : 0)}</dt>
                <dd>Marge potentielle</dd>
              </div>
            </dl>
          </div>
          <CategoryStack categories={categories} />
        </article>}

        <article className={`card kpi ${kpis.expiring_lots ? 'kpi--alert' : ''}`}>
          <h2 className="card__title">Péremptions à 90 jours</h2>
          <div className="kpi__body">
            <div>
              <div className="kpi__value">
                {n(kpis.expiring_lots)} <small>lots</small>
              </div>
              <p className="kpi__caption">{money ? `${dt(kpis.at_risk_value)} de marchandise à écouler` : 'à écouler en priorité'}</p>
            </div>
            <dl className="kpi__legend">
              <div>
                <dt>{n(kpis.expired_lots)}</dt>
                <dd>Déjà périmés</dd>
              </div>
            </dl>
          </div>
          <Blister segments={expirySegs} cells={30} columns={15} label={`${kpis.expiring_lots} lots expirent dans les 90 jours`} />
          <Link to="/peremptions" className="cardlink">Planifier les promotions et retours</Link>
        </article>
      </section>

      <section className={`grid ${money ? 'grid--charts' : ''}`}>
        <article className="card">
          <header className="card__head">
            <h2 className="card__title">Flux de stock</h2>
            <div className="legend">
              <span><b className="dot dot--in" /> Entrées</span>
              <span><b className="dot dot--out" /> Sorties</span>
            </div>
          </header>
          <div className="split">
            <dl className="split__stats">
              <div>
                <dt>{n(totalIn)}</dt>
                <dd>unités reçues sur 6 mois</dd>
              </div>
              <div>
                <dt>{n(totalOut)}</dt>
                <dd>unités sorties sur 6 mois</dd>
              </div>
            </dl>
            <FlowBars data={monthly} />
          </div>
        </article>

        {money && <article className="card">
          <header className="card__head">
            <h2 className="card__title">Chiffre d'affaires</h2>
            <span className="muted small">par mois, ventes enregistrées</span>
          </header>
          <RevenueLine data={monthly} />
        </article>}
      </section>

      {money && <section className="insight">
        <span className="insight__icon">{up ? <TrendingUp size={22} /> : <TrendingDown size={22} />}</span>
        <div className="insight__main">
          <small>30 derniers jours</small>
          <strong>
            {dt(trend.current)} de ventes · {n(trend.units)} produits vendus
          </strong>
        </div>
        <p className="insight__text">
          {trend.change == null
            ? 'Pas encore assez d’historique pour comparer avec la période précédente.'
            : `${up ? 'Hausse' : 'Baisse'} de ${pct(Math.abs(trend.change))} par rapport aux 30 jours précédents. ${
                top_products[0] ? `Meilleure rotation : ${top_products[0].brand} ${top_products[0].name}.` : ''
              }`}
        </p>
        <div className="insight__capsules" aria-hidden>
          {top_products.slice(0, 5).map((p, i) => (
            <i key={p.id} style={{ height: `${30 + (p.units / (top_products[0]?.units || 1)) * 70}%`, '--d': i }} />
          ))}
        </div>
      </section>}

      <section className="grid grid--bottom">
        <article className="card">
          <header className="card__head">
            <h2 className="card__title">À traiter</h2>
            <Link to="/produits?status=low" className="textlink">Tout voir</Link>
          </header>
          {attention.length === 0 ? (
            <Empty icon={PackageOpen} title="Rien à signaler">Tous les produits sont au-dessus de leur seuil.</Empty>
          ) : (
            <div className="tablewrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Produit</th>
                    <th>Situation</th>
                    <th>Priorité</th>
                    <th className="right">Détail</th>
                  </tr>
                </thead>
                <tbody>
                  {attention.map((a, i) => (
                    <tr key={i}>
                      <td>
                        <Link className="prodcell" to={`/produits?open=${a.product_id}`}>
                          <Brand brand={a.brand} color={a.color} image={a.image} />
                          <span>
                            <strong>{a.name}</strong>
                            <small>{a.brand}</small>
                          </span>
                        </Link>
                      </td>
                      <td className="nowrap">{a.issue}</td>
                      <td><Badge tone={PRIORITY[a.priority][0]}>{PRIORITY[a.priority][1]}</Badge></td>
                      <td className="right muted num nowrap">{a.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </article>

        <article className="card">
          <header className="card__head card__head--stack">
            <h2 className="card__title">Commande suggérée</h2>
            <span className="muted small">Pour revenir au stock maximum</span>
          </header>
          {reorder.length === 0 ? (
            <Empty icon={PackageOpen} title="Aucune commande nécessaire" />
          ) : (
            <>
              <ul className="reorder">
                {reorder.map((r) => (
                  <li key={r.product_id}>
                    <span className="reorder__name">
                      <strong>{r.name}</strong>
                      <small>{r.supplier || 'Sans fournisseur'}</small>
                    </span>
                    <span className="reorder__qty num">
                      {r.quantity} <i>→</i> <b>{r.quantity + r.suggested}</b>
                    </span>
                    {money && <span className="reorder__cost num">{dt(r.cost)}</span>}
                  </li>
                ))}
              </ul>
              {money && (
                <footer className="reorder__total">
                  <span>Total estimé</span>
                  <strong className="num">{dt(reorder.reduce((s, r) => s + r.cost, 0))}</strong>
                </footer>
              )}
            </>
          )}
        </article>
      </section>
    </div>
  )
}
