import { useState } from 'react'
import { Download, Wallet, X } from 'lucide-react'
import { api } from '../lib/api'
import { n, price } from '../lib/format'
import { isoDay, presetRange } from '../lib/period'
import { Empty, ErrorState, Loader, useFetch } from '../components/ui'

// Raccourcis de période : ceux du registre, plus le mois dernier et l'année.
const PRESETS = [
  { key: 'day', label: 'Aujourd’hui', range: () => presetRange('day') },
  { key: 'week', label: 'Cette semaine', range: () => presetRange('week') },
  { key: 'month', label: 'Ce mois-ci', range: () => presetRange('month') },
  {
    key: 'last', label: 'Mois dernier', range: () => {
      const d = new Date()
      return { date_from: isoDay(new Date(d.getFullYear(), d.getMonth() - 1, 1)), date_to: isoDay(new Date(d.getFullYear(), d.getMonth(), 0)) }
    },
  },
  {
    key: 'year', label: 'Cette année', range: () => {
      const y = new Date().getFullYear()
      return { date_from: `${y}-01-01`, date_to: `${y}-12-31` }
    },
  },
]
const GROUPS = [['day', 'Par jour'], ['month', 'Par mois']]

const fmtDay = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString('fr-FR', { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' })

/** Recettes (admin) : l'argent encaissé par les factures client sur la période choisie, avec export CSV. */
export default function Revenue() {
  const [range, setRange] = useState(() => presetRange('month'))
  const [group, setGroup] = useState('day')
  const valid = range.date_from && range.date_to && range.date_from <= range.date_to
  const params = { ...range, group }
  const { data, loading, error, reload } = useFetch(
    () => (valid ? api.revenue(params) : Promise.resolve(null)), [range.date_from, range.date_to, group],
  )
  const preset = PRESETS.find((p) => {
    const r = p.range()
    return r.date_from === range.date_from && r.date_to === range.date_to
  })?.key
  const set = (k) => (e) => setRange((r) => ({ ...r, [k]: e.target.value }))
  const t = data?.totals
  const max = Math.max(...(data?.rows || []).map((r) => Number(r.ttc)), 1)

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Recettes</h1>
          <p className="pagehead__sub">L’argent encaissé par les factures client sur la période de votre choix</p>
        </div>
        <div className="pagehead__actions">
          {valid ? (
            <a className="btn btn--primary" href={api.revenueExportUrl(range)} download>
              <Download size={17} /> Exporter en CSV
            </a>
          ) : (
            <button className="btn btn--primary" disabled><Download size={17} /> Exporter en CSV</button>
          )}
        </div>
      </header>

      <div className="movebar">
        <div className="segmented" role="group" aria-label="Période rapide">
          {PRESETS.map((p) => (
            <button key={p.key} aria-pressed={preset === p.key} className={preset === p.key ? 'is-on' : ''} onClick={() => setRange(p.range())}>
              {p.label}
            </button>
          ))}
        </div>
        <div className="segmented" role="tablist" aria-label="Regrouper">
          {GROUPS.map(([key, label]) => (
            <button key={key} role="tab" aria-selected={group === key} className={group === key ? 'is-on' : ''} onClick={() => setGroup(key)}>
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="card filters" role="search" aria-label="Choisir la période">
        <label className="filter">
          <span>Du</span>
          <input type="date" value={range.date_from} max={range.date_to || undefined} onChange={set('date_from')} />
        </label>
        <label className="filter">
          <span>Au</span>
          <input type="date" value={range.date_to} min={range.date_from || undefined} onChange={set('date_to')} />
        </label>
        {!preset && (
          <button className="textlink" onClick={() => setRange(presetRange('month'))}><X size={15} /> Revenir au mois en cours</button>
        )}
      </div>

      {!valid ? (
        <Empty icon={Wallet} title="Choisissez une période">Indiquez une date de début et une date de fin (la fin après le début).</Empty>
      ) : error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : !data ? (
        <Loader />
      ) : (
        <>
          <section className="revenue__kpis" aria-label="Totaux de la période">
            <div className="card revenue__main">
              <span className="revenue__label">Total encaissé (TTC)</span>
              <strong className="revenue__big num">{price(t.ttc)}</strong>
              <span className="muted">du {fmtDay(data.date_from)} au {fmtDay(data.date_to)}</span>
            </div>
            <dl className="card revenue__facts">
              <div><dt>Total HT</dt><dd className="num">{price(t.ht)}</dd></div>
              <div><dt>TVA collectée</dt><dd className="num">{price(t.tva)}</dd></div>
              <div><dt>Factures</dt><dd className="num">{n(t.count)}</dd></div>
              <div><dt>Articles vendus</dt><dd className="num">{n(t.items)}</dd></div>
              <div><dt>Panier moyen</dt><dd className="num">{price(t.average)}</dd></div>
              <div><dt>Annulées (non comptées)</dt><dd className="num">{n(data.cancelled.count)} · {price(data.cancelled.ttc)}</dd></div>
            </dl>
          </section>

          {data.rows.length === 0 ? (
            <Empty icon={Wallet} title="Aucune vente sur cette période">Les factures émises entre ces deux dates apparaîtront ici.</Empty>
          ) : (
            <div className="revenue__grid">
              <section className="card">
                <h2 className="card__title revenue__title">{group === 'day' ? 'Recettes par jour' : 'Recettes par mois'}</h2>
                <div className="tablewrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>{group === 'day' ? 'Jour' : 'Mois'}</th>
                        <th className="right">Factures</th>
                        <th className="right">HT</th>
                        <th className="right">TVA</th>
                        <th className="right">TTC</th>
                        <th aria-hidden="true" className="revenue__barcol" />
                      </tr>
                    </thead>
                    <tbody>
                      {data.rows.map((r) => (
                        <tr key={r.period}>
                          <td className="nowrap">{group === 'day' ? fmtDay(r.period) : r.label}</td>
                          <td className="right num">{n(r.count)}</td>
                          <td className="right num nowrap">{price(r.ht)}</td>
                          <td className="right num nowrap">{price(r.tva)}</td>
                          <td className="right num nowrap"><strong>{price(r.ttc)}</strong></td>
                          <td className="revenue__barcol" aria-hidden="true">
                            <span className="revenue__bar" style={{ width: `${(Number(r.ttc) / max) * 100}%` }} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                    <tfoot>
                      <tr>
                        <th>Total</th>
                        <th className="right num">{n(t.count)}</th>
                        <th className="right num nowrap">{price(t.ht)}</th>
                        <th className="right num nowrap">{price(t.tva)}</th>
                        <th className="right num nowrap">{price(t.ttc)}</th>
                        <th className="revenue__barcol" />
                      </tr>
                    </tfoot>
                  </table>
                </div>
              </section>

              <section className="card">
                <h2 className="card__title revenue__title">Par taux de TVA</h2>
                <div className="tablewrap">
                <table className="table">
                  <thead><tr><th>Taux</th><th className="right">HT</th><th className="right">TVA</th><th className="right">TTC</th></tr></thead>
                  <tbody>
                    {data.rates.map((r) => (
                      <tr key={r.rate}>
                        <td className="num">{Number(r.rate).toLocaleString('fr-FR')} %</td>
                        <td className="right num nowrap">{price(r.ht)}</td>
                        <td className="right num nowrap">{price(r.tva)}</td>
                        <td className="right num nowrap">{price(r.ttc)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                </div>
                <p className="muted revenue__note">
                  Une facture compte le jour où elle est émise. Les factures annulées ne sont pas comptées.
                  {loading && ' Mise à jour…'}
                </p>
              </section>
            </div>
          )}
        </>
      )}
    </div>
  )
}
