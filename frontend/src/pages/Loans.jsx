import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowDownLeft, ArrowLeft, ArrowUpRight, Handshake, Plus, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { n, date, dateTime } from '../lib/format'
import { sellable } from '../lib/stock'
import { Badge, Empty, ErrorState, Field, Loader, useFetch, useToast } from '../components/ui'
import ProductPicker from '../components/ProductPicker'
import { PartnerEditor } from './Partners'

const STATUS_TONE = { OPEN: 'warn', PARTIALLY_RETURNED: 'warn', CLOSED: 'ok' }
const today = () => new Date().toLocaleDateString('en-CA')

export default function Loans() {
  const navigate = useNavigate()
  const [direction, setDirection] = useState('')
  const [status, setStatus] = useState('open')
  const { data, loading, error, reload } = useFetch(() => api.loans({ direction, status }), [direction, status])

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Prêts et emprunts</h1>
          <p className="pagehead__sub">Produits prêtés à d’autres parapharmacies ou empruntés chez elles</p>
        </div>
        <div className="pagehead__actions">
          <Link className="btn" to="/partenaires">Soldes par partenaire</Link>
          <Link className="btn btn--primary" to="/prets/nouveau"><Plus size={17} /> Nouveau prêt / emprunt</Link>
        </div>
      </header>

      <div className="toolbar">
        <div className="segmented" role="tablist" aria-label="Sens">
          {[['', 'Tous'], ['OUT', 'Nos prêts'], ['IN', 'Nos emprunts']].map(([key, label]) => (
            <button key={key} role="tab" aria-selected={direction === key} className={direction === key ? 'is-on' : ''} onClick={() => setDirection(key)}>{label}</button>
          ))}
        </div>
        <div className="segmented" role="tablist" aria-label="État">
          {[['open', 'En cours'], ['CLOSED', 'Soldés'], ['', 'Tous']].map(([key, label]) => (
            <button key={key} role="tab" aria-selected={status === key} className={status === key ? 'is-on' : ''} onClick={() => setStatus(key)}>{label}</button>
          ))}
        </div>
      </div>

      <article className="card card--flush">
        {loading && !data ? (
          <Loader />
        ) : error ? (
          <ErrorState error={error} onRetry={reload} />
        ) : data.length === 0 ? (
          <Empty icon={Handshake} title="Aucun prêt pour ces filtres" action={<Link className="btn btn--primary" to="/prets/nouveau">Enregistrer un prêt</Link>}>
            Un prêt sort le stock, un emprunt le fait entrer. Les retours se notent sur chaque prêt.
          </Empty>
        ) : (
          <div className="tablewrap">
            <table className="table">
              <thead>
                <tr>
                  <th>N°</th><th>Date</th><th>Parapharmacie</th><th>Sens</th>
                  <th className="right">En attente</th><th>État</th>
                </tr>
              </thead>
              <tbody>
                {data.map((l) => (
                  <tr key={l.id} className={`row-link ${l.overdue ? 'is-late' : ''}`} onClick={() => navigate(`/prets/${l.id}`)}>
                    <td><Link to={`/prets/${l.id}`} className="invnum num" onClick={(e) => e.stopPropagation()}>{l.number}</Link></td>
                    <td className="nowrap">{date(l.date)}</td>
                    <td>{l.partner_name}</td>
                    <td><Direction value={l.direction} /></td>
                    <td className="right num">{n(l.pending_units)} u.</td>
                    <td className="nowrap">
                      <Badge tone={STATUS_TONE[l.status]}>{l.status_label}</Badge>
                      {l.overdue && <> <Badge tone="danger">{l.days_open} j</Badge></>}
                    </td>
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

function Direction({ value }) {
  return value === 'OUT'
    ? <span className="direction"><ArrowUpRight size={15} /> Prêt</span>
    : <span className="direction direction--in"><ArrowDownLeft size={15} /> Emprunt</span>
}

export function NewLoan() {
  const toast = useToast()
  const navigate = useNavigate()
  const { data: products } = useFetch(() => api.products(), [])
  const { data: partners, reload: reloadPartners } = useFetch(api.partners)
  const [head, setHead] = useState({ direction: 'OUT', partner: '', date: today(), note: '' })
  const [lines, setLines] = useState([])
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const [newPartner, setNewPartner] = useState(false)
  const out = head.direction === 'OUT'

  function add(p) {
    setLines((ls) => (ls.some((l) => l.product.id === p.id)
      ? ls.map((l) => (l.product.id === p.id ? { ...l, quantity: Number(l.quantity) + 1 } : l))
      : [...ls, { product: p, quantity: 1, lot_number: '', expiry_date: '' }]))
  }
  const update = (i, patch) => setLines((ls) => ls.map((l, k) => (k === i ? { ...l, ...patch } : l)))

  async function save() {
    setSaving(true)
    setErrors({})
    try {
      const loan = await api.createLoan({
        direction: head.direction,
        partner: head.partner ? Number(head.partner) : null,
        date: head.date,
        note: head.note,
        lines: lines.map((l) => ({
          product: l.product.id,
          quantity: Number(l.quantity),
          ...(out ? {} : { lot_number: l.lot_number, expiry_date: l.expiry_date || null }),
        })),
      })
      toast(`${loan.direction_label} ${loan.number} enregistré`)
      navigate(`/prets/${loan.id}`, { replace: true })
    } catch (er) {
      setErrors(er.fields || {})
      toast(er.message, 'danger')
      setSaving(false)
    }
  }

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <Link to="/prets" className="textlink backlink"><ArrowLeft size={15} /> Prêts et emprunts</Link>
          <h1>{out ? 'Nouveau prêt' : 'Nouvel emprunt'}</h1>
          <p className="pagehead__sub">
            {out ? 'Les produits sortent de notre stock (lot qui expire en premier)' : 'Les produits empruntés entrent dans notre stock'}
          </p>
        </div>
      </header>

      <div className="invoice-editor">
        <article className="card card--flush">
          <div className="typepick typepick--two loanpick" role="radiogroup" aria-label="Sens">
            {[['OUT', 'Nous prêtons', ArrowUpRight], ['IN', 'Nous empruntons', ArrowDownLeft]].map(([key, label, Icon]) => (
              <button key={key} type="button" role="radio" aria-checked={head.direction === key}
                className={`typepick__opt typepick__opt--${key === 'OUT' ? 'out' : 'in'} ${head.direction === key ? 'is-on' : ''}`}
                onClick={() => setHead((h) => ({ ...h, direction: key }))}>
                <Icon size={18} /> {label}
              </button>
            ))}
          </div>
          <ProductPicker products={products} onPick={add} needsStock={out} showPrice={null} autoFocus={false} />
          {lines.length === 0 ? (
            <Empty icon={Handshake} title="Aucun produit">Ajoutez les produits {out ? 'prêtés' : 'empruntés'}.</Empty>
          ) : (
            <div className="tablewrap">
              <table className="table invlines">
                <thead>
                  <tr>
                    <th>Produit</th><th className="right">Qté</th>
                    {!out && <><th>N° de lot</th><th>Péremption</th></>}
                    <th><span className="sr-only">Retirer</span></th>
                  </tr>
                </thead>
                <tbody>
                  {lines.map((l, i) => {
                    const left = sellable(l.product)
                    const over = out && Number(l.quantity) > left
                    return (
                      <tr key={l.product.id} className={over || Number(errors.line) === i ? 'is-bad' : ''}>
                        <td>
                          <span className="invlines__prod">
                            <strong>{l.product.name}</strong>
                            <small className={over ? 'invlines__warn' : ''}>{l.product.brand}{out ? ` · ${over ? `Seulement ${n(left)}` : n(left)} en stock` : ''}</small>
                          </span>
                        </td>
                        <td className="right">
                          <input className="cellinput cellinput--qty num" type="number" min="1" inputMode="numeric" value={l.quantity}
                            onChange={(e) => update(i, { quantity: e.target.value })} aria-label={`Quantité : ${l.product.name}`} />
                        </td>
                        {!out && (
                          <>
                            <td><input className="cellinput cellinput--text" value={l.lot_number} placeholder="Facultatif" maxLength={40} spellCheck={false}
                              onChange={(e) => update(i, { lot_number: e.target.value })} aria-label={`Numéro de lot : ${l.product.name}`} /></td>
                            <td><input className="cellinput cellinput--date" type="date" required value={l.expiry_date} min={today()}
                              onChange={(e) => update(i, { expiry_date: e.target.value })} aria-label={`Date de péremption : ${l.product.name}`} /></td>
                          </>
                        )}
                        <td className="right">
                          <button type="button" className="iconbtn" onClick={() => setLines((ls) => ls.filter((_, k) => k !== i))} aria-label={`Retirer ${l.product.name}`} title="Retirer">
                            <Trash2 size={16} />
                          </button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </article>

        <aside className="card invoice-summary">
          <Field label="Parapharmacie" error={errors.partner?.[0]}>
            <select required value={head.partner} onChange={(e) => setHead((h) => ({ ...h, partner: e.target.value }))}>
              <option value="" disabled>Choisir…</option>
              {partners?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
          <button type="button" className="textlink clientpick__new" onClick={() => setNewPartner(true)}><Plus size={15} /> Nouvelle parapharmacie</button>
          <Field label="Date" error={errors.date?.[0]}>
            <input type="date" value={head.date} max={today()} onChange={(e) => setHead((h) => ({ ...h, date: e.target.value }))} />
          </Field>
          <Field label="Note" hint="Facultatif">
            <input value={head.note} maxLength={200} onChange={(e) => setHead((h) => ({ ...h, note: e.target.value }))} />
          </Field>
          <dl className="invoice-summary__total">
            <div className="is-grand"><dt>Unités</dt><dd className="num">{n(lines.reduce((s, l) => s + (Number(l.quantity) || 0), 0))}</dd></div>
          </dl>
          <button className="btn btn--primary invoice-summary__go" onClick={save} disabled={saving || lines.length === 0}>
            {saving ? 'Enregistrement…' : out ? 'Enregistrer le prêt' : 'Enregistrer l’emprunt'}
          </button>
        </aside>
      </div>

      {newPartner && (
        <PartnerEditor
          partner={{}}
          onClose={() => setNewPartner(false)}
          onSaved={(p) => { setNewPartner(false); reloadPartners(); setHead((h) => ({ ...h, partner: String(p.id) })) }}
        />
      )}
    </div>
  )
}

export function LoanView() {
  const { id } = useParams()
  const toast = useToast()
  const { data: loan, loading, error, reload } = useFetch(() => api.loan(id), [id])
  const [back, setBack] = useState({})
  const [note, setNote] = useState('')
  const [saving, setSaving] = useState(false)

  if (loading && !loan) return <Loader />
  if (error) return <ErrorState error={error} onRetry={reload} />

  const out = loan.direction === 'OUT'
  const open = loan.status !== 'CLOSED'
  const total = Object.values(back).reduce((s, v) => s + (Number(v) || 0), 0)

  async function submit(e) {
    e.preventDefault()
    setSaving(true)
    try {
      await api.loanReturn(loan.id, {
        note,
        lines: loan.lines.filter((l) => Number(back[l.id]) > 0).map((l) => ({ line: l.id, quantity: Number(back[l.id]) })),
      })
      toast(out ? `Retour de ${n(total)} unité(s) enregistré` : `${n(total)} unité(s) rendue(s)`)
      setBack({})
      setNote('')
      reload()
    } catch (er) {
      toast(er.message, 'danger')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <Link to="/prets" className="textlink backlink"><ArrowLeft size={15} /> Prêts et emprunts</Link>
          <h1 className="num">{loan.number}</h1>
          <p className="pagehead__sub">
            {out ? 'Prêté à' : 'Emprunté à'} {loan.partner_name} le {date(loan.date)}
            {loan.created_by_name ? ` · saisi par ${loan.created_by_name}` : ''}
            {loan.closed_at ? ` · soldé le ${dateTime(loan.closed_at)}` : ''}
          </p>
        </div>
        <div className="pagehead__actions">
          <Badge tone={STATUS_TONE[loan.status]}>{loan.status_label}</Badge>
          {loan.overdue && <Badge tone="danger">Ouvert depuis {loan.days_open} jours</Badge>}
        </div>
      </header>

      <form className="card card--flush" onSubmit={submit}>
        <div className="tablewrap">
          <table className="table">
            <thead>
              <tr>
                <th>Produit</th>
                <th className="right">{out ? 'Prêté' : 'Emprunté'}</th>
                <th className="right">{out ? 'Rendu' : 'Déjà rendu'}</th>
                <th className="right">En attente</th>
                {open && <th className="right">{out ? 'Retour reçu' : 'Nous rendons'}</th>}
              </tr>
            </thead>
            <tbody>
              {loan.lines.map((l) => (
                <tr key={l.id}>
                  <td>
                    <span className="cellstack">
                      <strong>{l.product_name}</strong>
                      <small className="muted">{l.product_brand}{l.lot_number ? ` · lot ${l.lot_number}` : ''}{l.expiry_date ? ` · exp. ${date(l.expiry_date)}` : ''}</small>
                    </span>
                  </td>
                  <td className="right num">{n(l.quantity)}</td>
                  <td className="right num">{n(l.quantity_returned)}</td>
                  <td className="right num"><strong>{n(l.pending)}</strong></td>
                  {open && (
                    <td className="right nowrap">
                      {l.pending > 0 ? (
                        <>
                          <input className="cellinput cellinput--qty num" type="number" min="0" max={l.pending} inputMode="numeric"
                            value={back[l.id] ?? ''} placeholder="0"
                            onChange={(e) => setBack((b) => ({ ...b, [l.id]: e.target.value }))} aria-label={`Quantité rendue : ${l.product_name}`} />
                          <button type="button" className="btn btn--ghost btn--small" onClick={() => setBack((b) => ({ ...b, [l.id]: l.pending }))}>Tout</button>
                        </>
                      ) : <span className="muted">Soldé</span>}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {open && (
          <footer className="returnbar">
            <label className="returnbar__note">
              <span className="sr-only">Note du retour</span>
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (facultatif)…" maxLength={200} />
            </label>
            <button className="btn btn--primary" disabled={saving || total === 0}>
              {saving ? 'Enregistrement…' : total ? `Enregistrer le retour (${n(total)} u.)` : 'Enregistrer le retour'}
            </button>
          </footer>
        )}
      </form>
      {loan.note && <p className="muted">{loan.note}</p>}
    </div>
  )
}
