import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDownToLine, ArrowUpFromLine, Download, FileText, Handshake, History, SlidersHorizontal, X } from 'lucide-react'
import { api } from '../lib/api'
import { n, price, dateTime } from '../lib/format'
import { documentPath } from '../lib/stock'
import { activePreset, PERIOD_PRESETS, presetRange } from '../lib/period'
import { Empty, ErrorState, Loader, useFetch, useToast } from '../components/ui'
import { useUser } from '../lib/user'

const EMPTY_FILTERS = { date_from: '', date_to: '', direction: '', type: '', product: '', partner: '', user: '', q: '' }
const DIRECTIONS = [['', 'Tous'], ['entree', 'Entrées'], ['sortie', 'Sorties']]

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
  const toast = useToast()
  const [pdfBusy, setPdfBusy] = useState(false)
  const set = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value }))
  const active = Object.values(filters).some(Boolean)
  const preset = activePreset(filters.date_from, filters.date_to)

  // Bon de réception de la période choisie : une seule date remplie = ce jour-là.
  async function downloadReport() {
    const from = filters.date_from || filters.date_to
    const to = filters.date_to || filters.date_from
    if (!from) return toast('Choisissez une période (aujourd’hui, semaine, mois ou deux dates) pour le bon.', 'danger')
    setPdfBusy(true)
    try {
      const [report, { buildPeriodPdf, periodPdfName }] = await Promise.all([
        api.movementReport({ date_from: from, date_to: to }),
        import('../lib/periodPdf'),
      ])
      const pdf = await buildPeriodPdf(report)
      pdf.save(periodPdfName(report))
      toast('Bon de réception téléchargé')
    } catch (er) {
      toast(er.message, 'danger')
    } finally {
      setPdfBusy(false)
    }
  }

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
          <button className="btn" onClick={downloadReport} disabled={pdfBusy}>
            <FileText size={17} /> {pdfBusy ? 'Création du bon…' : 'Bon de réception (PDF)'}
          </button>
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

      <div className="movebar">
        <div className="segmented" role="tablist" aria-label="Entrées ou sorties">
          {DIRECTIONS.map(([key, label]) => (
            <button key={key} role="tab" aria-selected={filters.direction === key} className={filters.direction === key ? 'is-on' : ''}
              onClick={() => setFilters((f) => ({ ...f, direction: key }))}>{label}</button>
          ))}
        </div>
        <div className="segmented" role="group" aria-label="Période rapide">
          {PERIOD_PRESETS.map((p) => (
            <button key={p.key} aria-pressed={preset === p.key} className={preset === p.key ? 'is-on' : ''}
              onClick={() => setFilters((f) => (preset === p.key ? { ...f, date_from: '', date_to: '' } : { ...f, ...presetRange(p.key) }))}>
              {p.label}
            </button>
          ))}
        </div>
      </div>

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
                        <b className={`dir dir--${m.direction}`}>{m.direction === 'entree' ? 'Entrée' : 'Sortie'}</b> · {m.type_label}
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
