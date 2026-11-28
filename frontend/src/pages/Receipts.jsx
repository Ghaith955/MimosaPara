import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, PackageCheck, Plus, Search, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { n, date, dateTime } from '../lib/format'
import { Badge, Empty, ErrorState, Field, Loader, useFetch, useToast } from '../components/ui'
import ProductPicker from '../components/ProductPicker'

const STATUS_TONE = { DRAFT: 'warn', VALIDATED: 'ok' }
const today = () => new Date().toLocaleDateString('en-CA') // AAAA-MM-JJ local

export default function Receipts() {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const navigate = useNavigate()
  const { data, loading, error, reload } = useFetch(() => api.receipts({ q, status }), [q, status])

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Réceptions</h1>
          <p className="pagehead__sub">Bons de réception fournisseur : le stock entre à la validation</p>
        </div>
        <div className="pagehead__actions">
          <Link className="btn btn--primary" to="/receptions/nouveau">
            <Plus size={17} /> Nouveau bon de réception
          </Link>
        </div>
      </header>

      <div className="toolbar">
        <label className="search search--inline">
          <Search size={16} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="N° de bon ou fournisseur…" aria-label="Rechercher un bon" autoComplete="off" />
        </label>
        <div className="segmented" role="tablist" aria-label="Filtrer par état">
          {[['', 'Tous'], ['DRAFT', 'Brouillons'], ['VALIDATED', 'Validés']].map(([key, label]) => (
            <button key={key} role="tab" aria-selected={status === key} className={status === key ? 'is-on' : ''} onClick={() => setStatus(key)}>
              {label}
            </button>
          ))}
        </div>
      </div>

      <article className="card card--flush">
        {loading && !data ? (
          <Loader />
        ) : error ? (
          <ErrorState error={error} onRetry={reload} />
        ) : data.length === 0 ? (
          <Empty icon={PackageCheck} title="Aucun bon de réception" action={<Link className="btn btn--primary" to="/receptions/nouveau">Créer un bon</Link>}>
            Enregistrez ici chaque livraison fournisseur : produits, quantités, lots et dates.
          </Empty>
        ) : (
          <div className="tablewrap">
            <table className="table">
              <thead>
                <tr>
                  <th>N°</th>
                  <th>Date</th>
                  <th>Fournisseur</th>
                  <th className="right">Lignes</th>
                  <th className="right">Unités</th>
                  <th>État</th>
                </tr>
              </thead>
              <tbody>
                {data.map((r) => (
                  <tr key={r.id} className="row-link" onClick={() => navigate(`/receptions/${r.id}`)}>
                    <td><Link to={`/receptions/${r.id}`} className="invnum num" onClick={(e) => e.stopPropagation()}>{r.number}</Link></td>
                    <td className="nowrap">{date(r.date)}</td>
                    <td>{r.supplier_name || <span className="muted">Sans fournisseur</span>}</td>
                    <td className="right num">{n(r.line_count)}</td>
                    <td className="right num">{n(r.units)}</td>
                    <td><Badge tone={STATUS_TONE[r.status]}>{r.status_label}</Badge></td>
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

/** /receptions/nouveau et /receptions/:id : brouillon modifiable, ou bon validé en lecture. */
export function ReceiptPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { data, loading, error, reload } = useFetch(() => (id ? api.receipt(id) : Promise.resolve(null)), [id])
  if (loading && !data && id) return <Loader variant="page" />
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (data?.status === 'VALIDATED') return <ReceiptView receipt={data} />
  // Après enregistrement : même bon → on relit ; nouveau bon → on va sur son adresse.
  const onSaved = (saved) => (String(saved.id) === String(id) ? reload() : navigate(`/receptions/${saved.id}`, { replace: true }))
  return <ReceiptEditor key={id || 'new'} receipt={data} onSaved={onSaved} />
}

function ReceiptView({ receipt }) {
  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <Link to="/receptions" className="textlink backlink"><ArrowLeft size={15} /> Réceptions</Link>
          <h1 className="num">{receipt.number}</h1>
          <p className="pagehead__sub">
            {receipt.supplier_name || 'Sans fournisseur'} · livré le {date(receipt.date)} · validé le {dateTime(receipt.validated_at)}
            {receipt.validated_by_name ? ` par ${receipt.validated_by_name}` : ''}
          </p>
        </div>
        <div className="pagehead__actions"><Badge tone="ok">Validé · stock entré</Badge></div>
      </header>
      <article className="card card--flush">
        <div className="tablewrap">
          <table className="table">
            <thead>
              <tr><th>Produit</th><th>Lot</th><th>Péremption</th><th className="right">Quantité</th></tr>
            </thead>
            <tbody>
              {receipt.lines.map((l) => (
                <tr key={l.id}>
                  <td><span className="cellstack"><strong>{l.product_name}</strong><small className="muted">{l.product_brand}</small></span></td>
                  <td className="num">{l.lot_label || l.lot_number}</td>
                  <td className="nowrap">{date(l.expiry_date)}</td>
                  <td className="right num"><strong>+{n(l.quantity)}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>
      {receipt.note && <p className="muted">{receipt.note}</p>}
    </div>
  )
}

function ReceiptEditor({ receipt, onSaved }) {
  const toast = useToast()
  const navigate = useNavigate()
  const { data: products } = useFetch(() => api.products(), [])
  const { data: suppliers } = useFetch(api.suppliers)
  const [head, setHead] = useState({ supplier: receipt?.supplier ?? '', date: receipt?.date ?? today(), note: receipt?.note ?? '' })
  const [lines, setLines] = useState(() =>
    (receipt?.lines || []).map((l) => ({ key: l.id, product: { id: l.product, name: l.product_name, brand: l.product_brand }, quantity: l.quantity, lot_number: l.lot_number, expiry_date: l.expiry_date })),
  )
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState(false)

  useEffect(() => setConfirming(false), [lines, head])

  const units = lines.reduce((s, l) => s + (Number(l.quantity) || 0), 0)
  const add = (p) => setLines((ls) => [...ls, { key: Math.random(), product: p, quantity: 1, lot_number: '', expiry_date: '' }])
  const update = (i, patch) => setLines((ls) => ls.map((l, k) => (k === i ? { ...l, ...patch } : l)))
  const lineError = (i, field) => {
    const e = errors.lines
    return Array.isArray(e) && typeof e[i] === 'object' ? e[i]?.[field]?.[0] : null
  }

  async function save(andValidate) {
    setBusy(true)
    setErrors({})
    try {
      const saved = await api.saveReceipt({
        id: receipt?.id,
        supplier: head.supplier ? Number(head.supplier) : null,
        date: head.date,
        note: head.note,
        lines: lines.map((l) => ({ product: l.product.id, quantity: Number(l.quantity), lot_number: l.lot_number, expiry_date: l.expiry_date || null })),
      })
      if (andValidate) {
        await api.validateReceipt(saved.id)
        toast(`${saved.number} validé : ${n(units)} unités entrées en stock`)
      } else {
        toast(`Brouillon ${saved.number} enregistré`)
      }
      setBusy(false)
      setConfirming(false)
      onSaved(saved)
    } catch (er) {
      setErrors(er.fields || {})
      toast(er.message, 'danger')
      setBusy(false)
      setConfirming(false)
    }
  }

  async function remove() {
    setBusy(true)
    try {
      await api.deleteReceipt(receipt.id)
      toast(`Brouillon ${receipt.number} supprimé`)
      navigate('/receptions', { replace: true })
    } catch (er) {
      toast(er.message, 'danger')
      setBusy(false)
    }
  }

  const summaryLine = errors.lines && !Array.isArray(errors.lines?.[0]) && typeof errors.lines?.[0] === 'string' ? errors.lines[0] : null

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <Link to="/receptions" className="textlink backlink"><ArrowLeft size={15} /> Réceptions</Link>
          <h1>{receipt ? `Brouillon ${receipt.number}` : 'Nouveau bon de réception'}</h1>
          <p className="pagehead__sub">Le stock n’augmente qu’à la validation du bon</p>
        </div>
        {receipt && (
          <div className="pagehead__actions">
            <button className="btn btn--danger-ghost" onClick={remove} disabled={busy}>Supprimer le brouillon</button>
          </div>
        )}
      </header>

      <div className="invoice-editor">
        <article className="card card--flush">
          <ProductPicker products={products} onPick={add} showPrice="purchase_price" />
          {summaryLine && <p className="formerror" role="alert">{summaryLine}</p>}
          {lines.length === 0 ? (
            <Empty icon={PackageCheck} title="Aucun produit sur le bon">Cherchez ou scannez chaque produit livré.</Empty>
          ) : (
            <div className="tablewrap">
              <table className="table invlines">
                <thead>
                  <tr>
                    <th>Produit</th>
                    <th className="right">Qté</th>
                    <th>N° de lot</th>
                    <th>Péremption</th>
                    <th><span className="sr-only">Retirer</span></th>
                  </tr>
                </thead>
                <tbody>
                  {lines.map((l, i) => (
                    <tr key={l.key} className={errors.line != null && Number(errors.line) === i ? 'is-bad' : ''}>
                      <td>
                        <span className="invlines__prod"><strong>{l.product.name}</strong><small>{l.product.brand}</small></span>
                      </td>
                      <td className="right">
                        <input className="cellinput cellinput--qty num" type="number" min="1" inputMode="numeric" value={l.quantity}
                          onChange={(e) => update(i, { quantity: e.target.value })} aria-label={`Quantité reçue : ${l.product.name}`} />
                        {lineError(i, 'quantity') && <small className="cellerror">{lineError(i, 'quantity')}</small>}
                      </td>
                      <td>
                        <input className="cellinput cellinput--text" value={l.lot_number} maxLength={40} placeholder="Facultatif"
                          onChange={(e) => update(i, { lot_number: e.target.value })} aria-label={`Numéro de lot : ${l.product.name}`} spellCheck={false} />
                      </td>
                      <td>
                        <input className="cellinput cellinput--date" type="date" required value={l.expiry_date} min={today()}
                          onChange={(e) => update(i, { expiry_date: e.target.value })} aria-label={`Date de péremption : ${l.product.name}`} />
                        {lineError(i, 'expiry_date') && <small className="cellerror">{lineError(i, 'expiry_date')}</small>}
                      </td>
                      <td className="right">
                        <button type="button" className="iconbtn" onClick={() => setLines((ls) => ls.filter((_, k) => k !== i))} aria-label={`Retirer ${l.product.name}`} title="Retirer">
                          <Trash2 size={16} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </article>

        <aside className="card invoice-summary">
          <Field label="Fournisseur (facultatif)" error={errors.supplier?.[0]}>
            <select value={head.supplier} onChange={(e) => setHead((h) => ({ ...h, supplier: e.target.value }))}>
              <option value="">Sans fournisseur</option>
              {suppliers?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </Field>
          <Field label="Date de livraison" error={errors.date?.[0]}>
            <input type="date" value={head.date} onChange={(e) => setHead((h) => ({ ...h, date: e.target.value }))} />
          </Field>
          <Field label="Note" hint="Facultatif : n° du bon de livraison fournisseur…">
            <input value={head.note} maxLength={200} onChange={(e) => setHead((h) => ({ ...h, note: e.target.value }))} />
          </Field>
          <dl className="invoice-summary__total">
            <div><dt>Lignes</dt><dd className="num">{n(lines.length)}</dd></div>
            <div className="is-grand"><dt>Unités reçues</dt><dd className="num">{n(units)}</dd></div>
          </dl>
          {confirming ? (
            <div className="confirm confirm--stack" role="alertdialog" aria-label="Confirmer la validation">
              <p>Valider le bon ? {n(units)} unités entrent en stock, et le bon ne sera plus modifiable.</p>
              <button className="btn btn--ghost" onClick={() => setConfirming(false)} disabled={busy}>Revenir</button>
              <button className="btn btn--primary" onClick={() => save(true)} disabled={busy}>{busy ? 'Validation…' : 'Oui, valider'}</button>
            </div>
          ) : (
            <>
              <button className="btn btn--primary invoice-summary__go" onClick={() => setConfirming(true)} disabled={busy || lines.length === 0}>
                Valider la réception
              </button>
              <button className="btn" onClick={() => save(false)} disabled={busy || lines.length === 0}>
                {busy ? 'Enregistrement…' : 'Enregistrer le brouillon'}
              </button>
            </>
          )}
        </aside>
      </div>
    </div>
  )
}
