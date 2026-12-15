import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, CheckCircle2, Download, PackageCheck, Plus, Printer, Search, Trash2, TriangleAlert } from 'lucide-react'
import { api } from '../lib/api'
import { n, date, dateTime, price } from '../lib/format'
import { useUser } from '../lib/user'
import { Badge, Empty, ErrorState, Field, Loader, useFetch, useToast } from '../components/ui'
import ProductPicker from '../components/ProductPicker'

const STATUS_TONE = { DRAFT: 'warn', VALIDATED: 'ok' }
const DOC_TYPES = [['BL', 'Bon de livraison'], ['FACTURE', 'Facture']]
const today = () => new Date().toLocaleDateString('en-CA') // AAAA-MM-JJ local
const millimes = (v) => Math.round((Number(v) || 0) * 1000)

/** Sous-total HT d'une ligne en millimes : quantité × prix HT, moins la remise %, comme le serveur. */
const lineHt = (l) => Math.round((Number(l.quantity) || 0) * millimes(l.unit_price) * (1 - (Number(l.discount) || 0) / 100))

/** Totaux en millimes entiers, comme le serveur : HT (et HT par taux de TVA), TVA arrondie au millime, timbre, TTC. */
function computeTotals(lines, timbre) {
  let ht = 0
  let tva = 0
  const rates = {}
  for (const l of lines) {
    const base = lineHt(l)
    const rate = Number(l.tva_rate) || 0
    ht += base
    tva += (base * rate) / 100
    rates[rate] = (rates[rate] || 0) + base
  }
  tva = Math.round(tva)
  const stamp = millimes(timbre)
  return {
    ht, tva, timbre: stamp, ttc: ht + tva + stamp,
    rates: Object.entries(rates).map(([rate, base]) => ({ rate: Number(rate), ht: base })).sort((x, y) => x.rate - y.rate),
  }
}

/** Facturation d'un document : facture directe, BL regroupé dans une facture fournisseur, ou BL à facturer. */
function Billing({ receipt, linked }) {
  if (receipt.doc_type === 'FACTURE') return <span className="muted">Facture directe</span>
  if (receipt.supplier_invoice) {
    return linked ? (
      <Link to={`/factures-fournisseurs/${receipt.supplier_invoice.id}`} className="textlink" onClick={(e) => e.stopPropagation()}>
        Facturé · {receipt.supplier_invoice.number}
      </Link>
    ) : <span>Facturé · {receipt.supplier_invoice.number}</span>
  }
  return receipt.status === 'VALIDATED' ? <Badge tone="warn">À facturer</Badge> : <span className="muted">—</span>
}

function PaperCheck({ paper, ttc }) {
  if (paper === '' || paper == null) return <div className="supinv__check" role="status">Saisissez le net à payer du papier pour le comparer</div>
  const gap = millimes(paper) - ttc
  return gap === 0 ? (
    <div className="supinv__check is-ok" role="status"><CheckCircle2 size={18} /> Le total correspond au papier</div>
  ) : (
    <div className="supinv__check is-bad" role="status">
      <TriangleAlert size={18} /> Écart de {price(Math.abs(gap) / 1000)} : {gap > 0 ? 'le papier est plus élevé' : 'la saisie est plus élevée'}
    </div>
  )
}

export default function Receipts() {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [docType, setDocType] = useState('')
  const navigate = useNavigate()
  const { isAdmin } = useUser()
  const { data, loading, error, reload } = useFetch(() => api.receipts({ q, status, doc_type: docType }), [q, status, docType])

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Réceptions</h1>
          <p className="pagehead__sub">Bons de livraison et factures fournisseur : le stock entre à la validation</p>
        </div>
        <div className="pagehead__actions">
          <Link className="btn btn--primary" to="/receptions/nouveau">
            <Plus size={17} /> Nouvelle réception
          </Link>
        </div>
      </header>

      <div className="toolbar">
        <label className="search search--inline">
          <Search size={16} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="N° de bon, n° fournisseur ou fournisseur…" aria-label="Rechercher une réception" autoComplete="off" />
        </label>
        <div className="segmented" role="tablist" aria-label="Filtrer par type">
          {[['', 'Tous'], ['BL', 'BL'], ['FACTURE', 'Factures']].map(([key, label]) => (
            <button key={key} role="tab" aria-selected={docType === key} className={docType === key ? 'is-on' : ''} onClick={() => setDocType(key)}>
              {label}
            </button>
          ))}
        </div>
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
          <Empty icon={PackageCheck} title="Aucune réception" action={<Link className="btn btn--primary" to="/receptions/nouveau">Nouvelle réception</Link>}>
            Enregistrez ici chaque bon de livraison ou facture fournisseur : produits, prix, quantités, lots et dates.
          </Empty>
        ) : (
          <div className="tablewrap">
            <table className="table">
              <thead>
                <tr>
                  <th>N°</th>
                  <th>Type</th>
                  <th>N° fournisseur</th>
                  <th>Date</th>
                  <th>Fournisseur</th>
                  <th>Échéance</th>
                  <th className="right">Total TTC</th>
                  <th>État</th>
                  <th>Facturation</th>
                </tr>
              </thead>
              <tbody>
                {data.map((r) => (
                  <tr key={r.id} className="row-link" onClick={() => navigate(`/receptions/${r.id}`)}>
                    <td><Link to={`/receptions/${r.id}`} className="invnum num" onClick={(e) => e.stopPropagation()}>{r.number}</Link></td>
                    <td><Badge tone={r.doc_type === 'FACTURE' ? 'neutral' : 'ok'}>{r.doc_type === 'FACTURE' ? 'Facture' : 'BL'}</Badge></td>
                    <td className="num">{r.supplier_ref || <span className="muted">—</span>}</td>
                    <td className="nowrap">{date(r.date)}</td>
                    <td>{r.supplier_name || <span className="muted">Sans fournisseur</span>}</td>
                    <td className="nowrap">{date(r.due_date)}</td>
                    <td className="right num nowrap">{price(r.totals.total_ttc)}</td>
                    <td><Badge tone={STATUS_TONE[r.status]}>{r.status_label}</Badge></td>
                    <td className="nowrap"><Billing receipt={r} linked={isAdmin} /></td>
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

/** /receptions/nouveau et /receptions/:id : brouillon modifiable, ou document validé en lecture. */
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

/** Bas de document, comme sur l'ancien logiciel : HT par taux de TVA, Mt TVA, timbre, TTC. */
function Totals({ t, isFacture }) {
  return (
    <div className="recv__totals">
      <dl className="recv__rates" aria-label="Base HT par taux de TVA">
        {t.rates.length === 0 ? (
          <div><dt>HT</dt><dd className="num">{price(0)}</dd></div>
        ) : t.rates.map((r) => (
          <div key={r.rate}><dt>HT {r.rate.toLocaleString('fr-FR')} %</dt><dd className="num">{price(r.ht / 1000)}</dd></div>
        ))}
      </dl>
      <dl className="recv__sums">
        <div><dt>Total HT</dt><dd className="num">{price(t.ht / 1000)}</dd></div>
        <div><dt>Mt TVA</dt><dd className="num">{price(t.tva / 1000)}</dd></div>
        <div><dt>Timbre</dt><dd className="num">{isFacture ? price(t.timbre / 1000) : '—'}</dd></div>
        <div className="is-grand"><dt>TTC</dt><dd className="num">{price(t.ttc / 1000)}</dd></div>
      </dl>
    </div>
  )
}

const fromServer = (totals) => ({
  ht: millimes(totals.total_ht), tva: millimes(totals.total_tva), timbre: millimes(totals.timbre), ttc: millimes(totals.total_ttc),
  rates: (totals.rates || []).map((r) => ({ rate: Number(r.rate), ht: millimes(r.ht) })),
})

/** Lignes d'un document validé (aussi utilisé dans le détail d'un BL depuis les factures fournisseurs). */
export function ReceiptLinesTable({ lines }) {
  return (
    <div className="tablewrap">
      <table className="table recv__grid">
        <thead>
          <tr>
            <th>Code</th><th>Désignation</th><th className="right">PU achat HT</th><th className="right">TVA</th>
            <th className="right">Qté</th><th className="right">Rem.</th><th>Péremption</th><th className="right">S/Total HT</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((l) => (
            <tr key={l.id}>
              <td className="num muted">{l.barcode}</td>
              <td><span className="cellstack"><strong>{l.product_name}</strong><small className="muted">{l.product_brand}{l.lot_label || l.lot_number ? ` · lot ${l.lot_label || l.lot_number}` : ''}</small></span></td>
              <td className="right num nowrap">{price(l.unit_price)}</td>
              <td className="right num nowrap">{Number(l.tva_rate).toLocaleString('fr-FR')} %</td>
              <td className="right num"><strong>{n(l.quantity)}</strong></td>
              <td className="right num nowrap">{Number(l.discount) ? `${Number(l.discount).toLocaleString('fr-FR')} %` : '—'}</td>
              <td className="nowrap">{date(l.expiry_date)}</td>
              <td className="right num nowrap">{price(l.subtotal)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

async function makeReceiptPdf(receipt) {
  const [company, { buildReceiptPdf, receiptPdfName }] = await Promise.all([
    api.companySettings().catch(() => null), import('../lib/receiptPdf'),
  ])
  return { pdf: await buildReceiptPdf(receipt, company), name: receiptPdfName(receipt) }
}

function ReceiptView({ receipt }) {
  const { isAdmin } = useUser()
  const toast = useToast()

  async function download() {
    try {
      const { pdf, name } = await makeReceiptPdf(receipt)
      pdf.save(name)
    } catch (er) {
      toast(er.message || 'PDF impossible à créer', 'danger')
    }
  }

  async function print() {
    try {
      const { pdf } = await makeReceiptPdf(receipt)
      pdf.autoPrint()
      window.open(pdf.output('bloburl'), '_blank')
    } catch (er) {
      toast(er.message || 'Impression impossible', 'danger')
    }
  }
  const isFacture = receipt.doc_type === 'FACTURE'
  const t = fromServer(receipt.totals)
  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <Link to="/receptions" className="textlink backlink"><ArrowLeft size={15} /> Réceptions</Link>
          <h1 className="num">{receipt.number}</h1>
          <p className="pagehead__sub">
            {receipt.doc_type_label}{receipt.supplier_ref ? ` n° ${receipt.supplier_ref}` : ''} · {receipt.supplier_name || 'Sans fournisseur'} ·
            du {date(receipt.date)}{receipt.due_date ? ` · échéance le ${date(receipt.due_date)}` : ''} · validé le {dateTime(receipt.validated_at)}
          </p>
        </div>
        <div className="pagehead__actions">
          <Badge tone="ok">Validé · stock entré</Badge>
          <button className="btn" onClick={print}><Printer size={16} /> Imprimer</button>
          <button className="btn" onClick={download}><Download size={16} /> PDF</button>
        </div>
      </header>
      <dl className="card recv__facts">
        <div><dt>Opérateur</dt><dd>{receipt.operator_name || '—'}</dd></div>
        <div><dt>Type</dt><dd>{receipt.doc_type_label}</dd></div>
        <div><dt>Fournisseur</dt><dd>{receipt.supplier_name || 'Sans fournisseur'}</dd></div>
        <div><dt>N°</dt><dd className="num">{receipt.supplier_ref || '—'}</dd></div>
        <div><dt>Date</dt><dd>{date(receipt.date)}</dd></div>
        <div><dt>Échéance</dt><dd>{date(receipt.due_date) || '—'}</dd></div>
        <div><dt>Facturation</dt><dd><Billing receipt={receipt} linked={isAdmin} /></dd></div>
      </dl>
      <article className="card card--flush">
        <ReceiptLinesTable lines={receipt.lines} />
        {receipt.note && <p className="muted supinv__note">{receipt.note}</p>}
      </article>
      <section className="card recv__foot">
        <Totals t={t} isFacture={isFacture} />
        {receipt.paper_total != null && (
          <div className="recv__check">
            <dl className="recv__sums"><div><dt>Net à payer du papier</dt><dd className="num">{price(receipt.paper_total)}</dd></div></dl>
            <PaperCheck paper={receipt.paper_total} ttc={t.ttc} />
          </div>
        )}
      </section>
    </div>
  )
}

/** Saisie : tout ce que le fournisseur a livré entre la date et l'échéance (réceptions validées),
 *  additionné par produit, avec « Ajouter » pour le reprendre en ligne (quantité, prix, TVA et remise du papier). */
function DeliveredProducts({ supplier, supplierName, from, to, added, onAdd }) {
  const ok = from <= to
  const { data, loading, error, reload } = useFetch(
    () => (ok ? api.supplierProducts({ supplier, date_from: from, date_to: to }) : Promise.resolve([])), [supplier, from, to],
  )
  const rows = data || []
  const missing = rows.filter((r) => !added.has(r.product))
  return (
    <article className="card card--flush recv__delivered" aria-label="Produits livrés sur la période">
      <header className="supinv__prodhead">
        <h2>Produits livrés par {supplierName || 'ce fournisseur'} du {date(from)} au {date(to)}</h2>
        {missing.length > 0 && (
          <button type="button" className="btn btn--small" onClick={() => missing.forEach(onAdd)}>
            <Plus size={15} /> Tout ajouter ({n(missing.length)})
          </button>
        )}
      </header>
      {!ok ? (
        <p className="muted supinv__note">L’échéance est avant la date : aucune période à afficher.</p>
      ) : loading && !data ? <Loader /> : error ? <ErrorState error={error} onRetry={reload} /> : rows.length === 0 ? (
        <p className="muted supinv__note">Aucune réception validée de ce fournisseur sur cette période.</p>
      ) : (
        <>
          <p className="recv__warn"><TriangleAlert size={15} /> Ces produits sont déjà entrés en stock par leurs BL : en les ajoutant, ils entreront une deuxième fois à la validation.</p>
          <div className="tablewrap">
            <table className="table supinv__bls">
              <thead>
                <tr>
                  <th><span className="sr-only">Ajouter</span></th>
                  <th>Désignation</th><th className="right">Qté</th><th className="right">Dernier PU HT</th>
                  <th className="right">TVA</th><th className="right">Rem.</th><th className="right">Montant HT</th><th>BL</th><th>Code</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const done = added.has(r.product)
                  return (
                    <tr key={r.product}>
                      <td>
                        <button type="button" className={`btn btn--small nowrap ${done ? 'btn--ghost' : ''}`} disabled={done} onClick={() => onAdd(r)}
                          aria-label={done ? `${r.name} déjà dans les lignes` : `Ajouter ${r.name} aux lignes`}>
                          {done ? <><CheckCircle2 size={15} /> Ajouté</> : <><Plus size={15} /> Ajouter</>}
                        </button>
                      </td>
                      <td><span className="cellstack"><strong>{r.name}</strong><small className="muted">{r.brand}</small></span></td>
                      <td className="right num"><strong>{n(r.quantity)}</strong></td>
                      <td className="right num nowrap">{price(r.unit_price)}</td>
                      <td className="right num nowrap">{Number(r.tva_rate).toLocaleString('fr-FR')} %</td>
                      <td className="right num nowrap">{Number(r.discount) ? `${Number(r.discount).toLocaleString('fr-FR')} %` : '—'}</td>
                      <td className="right num nowrap">{price(r.total_ht)}</td>
                      <td className="num muted">{r.bl.join(', ')}</td>
                      <td className="num muted">{r.barcode}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </article>
  )
}

/** Raccourcis clavier de la saisie, comme sur l'ancien logiciel. */
const KEYS = [['F2', 'Fournisseur'], ['F3', 'BL / Facture'], ['F12', 'Ajouter un produit'], ['F5', 'Valider']]

function ReceiptEditor({ receipt, onSaved }) {
  const toast = useToast()
  const navigate = useNavigate()
  const { data: products } = useFetch(() => api.products(), [])
  const { data: suppliers } = useFetch(api.suppliers)
  const { data: defaults } = useFetch(api.receiptDefaults)
  const [head, setHead] = useState({
    operator_code: '', doc_type: receipt?.doc_type ?? 'BL', supplier: receipt?.supplier ?? '', supplier_ref: receipt?.supplier_ref ?? '',
    date: receipt?.date ?? today(), due_date: receipt?.due_date ?? '', paper_total: receipt?.paper_total ?? '', note: receipt?.note ?? '',
  })
  const [supplierCode, setSupplierCode] = useState('')
  const [lines, setLines] = useState(() =>
    (receipt?.lines || []).map((l) => ({
      key: l.id, product: { id: l.product, name: l.product_name, brand: l.product_brand, barcode: l.barcode, sale_price: l.sale_price },
      stock: l.stock, quantity: l.quantity, unit_price: l.unit_price, tva_rate: l.tva_rate, discount: Number(l.discount) || '',
      lot_number: l.lot_number, expiry_date: l.expiry_date,
    })),
  )
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const supplierRef = useRef(null)
  const pickerRef = useRef(null)

  useEffect(() => setConfirming(false), [lines, head])

  // Code fournisseur (ex. CNP) : retrouve le fournisseur, comme le champ « Fours. » + F2.
  useEffect(() => {
    if (!receipt?.supplier || !suppliers) return
    setSupplierCode(suppliers.find((x) => x.id === receipt.supplier)?.code || '')
  }, [suppliers, receipt?.supplier])

  function onSupplierCode(e) {
    const code = e.target.value.toUpperCase()
    setSupplierCode(code)
    const found = suppliers?.find((x) => x.code && x.code.toUpperCase() === code.trim())
    if (found) setHead((h) => ({ ...h, supplier: String(found.id) }))
  }

  function onSupplierSelect(e) {
    const id = e.target.value
    setHead((h) => ({ ...h, supplier: id }))
    setSupplierCode(suppliers?.find((x) => String(x.id) === id)?.code || '')
  }

  const isFacture = head.doc_type === 'FACTURE'
  const timbre = isFacture ? (defaults?.timbre_fiscal ?? receipt?.timbre ?? 0) : 0
  const t = computeTotals(lines, timbre)
  const gap = head.paper_total === '' ? null : millimes(head.paper_total) - t.ttc
  const units = lines.reduce((s, l) => s + (Number(l.quantity) || 0), 0)
  const add = (p, from = null) => setLines((ls) => [...ls, {
    key: Math.random(), product: p, stock: (p.lots || []).reduce((s, l) => s + l.quantity, 0),
    quantity: from ? from.quantity : 1,
    unit_price: from ? from.unit_price : p.purchase_price ?? '',
    tva_rate: from ? from.tva_rate : p.tva_rate ?? '',
    discount: from && Number(from.discount) ? Number(from.discount) : '', lot_number: '', expiry_date: '',
  }])
  // Produits livrés par ce fournisseur entre la date et l'échéance, à reprendre en lignes (« Ajouter »).
  const added = new Set(lines.map((l) => l.product.id))
  const addDelivered = (row) => {
    if (added.has(row.product)) return
    const p = products?.find((x) => x.id === row.product) || { id: row.product, name: row.name, brand: row.brand, barcode: row.barcode }
    add(p, row)
  }
  const update = (i, patch) => setLines((ls) => ls.map((l, k) => (k === i ? { ...l, ...patch } : l)))
  const setH = (k) => (e) => setHead((h) => ({ ...h, [k]: e.target.value }))
  const lineError = (i, field) => {
    const e = errors.lines
    return Array.isArray(e) && typeof e[i] === 'object' ? e[i]?.[field]?.[0] : null
  }

  // F2 fournisseur, F3 BL/Facture, F12 ajouter un produit, F5 valider (au lieu de recharger la page).
  useEffect(() => {
    function onKey(e) {
      if (e.key === 'F2') { e.preventDefault(); supplierRef.current?.focus(); supplierRef.current?.select() }
      else if (e.key === 'F3') { e.preventDefault(); setHead((h) => ({ ...h, doc_type: h.doc_type === 'FACTURE' ? 'BL' : 'FACTURE' })) }
      else if (e.key === 'F12') { e.preventDefault(); pickerRef.current?.querySelector('input')?.focus() }
      else if (e.key === 'F5') { e.preventDefault(); if (lines.length) setConfirming(true) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [lines.length])

  async function save(andValidate) {
    setBusy(true)
    setErrors({})
    try {
      const saved = await api.saveReceipt({
        id: receipt?.id,
        operator_code: head.operator_code,
        doc_type: head.doc_type,
        supplier: head.supplier ? Number(head.supplier) : null,
        supplier_ref: head.supplier_ref,
        date: head.date,
        due_date: head.due_date || null,
        paper_total: head.paper_total === '' ? null : head.paper_total,
        note: head.note,
        lines: lines.map((l) => ({
          product: l.product.id, quantity: Number(l.quantity),
          unit_price: l.unit_price === '' ? null : l.unit_price, tva_rate: l.tva_rate === '' ? null : l.tva_rate,
          discount: l.discount === '' ? 0 : l.discount,
          lot_number: l.lot_number, expiry_date: l.expiry_date || null,
        })),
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
  const docWord = isFacture ? 'la facture' : 'le bon de livraison'
  const supplierName = suppliers?.find((x) => String(x.id) === String(head.supplier))?.name

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <Link to="/receptions" className="textlink backlink"><ArrowLeft size={15} /> Réceptions</Link>
          <h1>{receipt ? `Brouillon ${receipt.number}` : 'Saisie d’un BL ou d’une facture'}</h1>
          <p className="pagehead__sub">Saisissez {docWord} produit par produit : le total doit être le même que sur le papier</p>
        </div>
        <div className="pagehead__actions">
          <span className="recv__keys" aria-label="Raccourcis clavier">
            {KEYS.map(([k, label]) => <span key={k}><kbd>{k}</kbd> {label}</span>)}
          </span>
          {receipt && <button className="btn btn--danger-ghost" onClick={remove} disabled={busy}>Supprimer le brouillon</button>}
        </div>
      </header>

      <section className="card recv__head" aria-label="En-tête du document">
        <Field label="Code opérateur" hint="Vide : votre compte" error={errors.operator_code?.[0]}>
          <input className="recv__code" value={head.operator_code} maxLength={10} onChange={(e) => setHead((h) => ({ ...h, operator_code: e.target.value.toUpperCase() }))}
            placeholder={receipt?.operator_name || '—'} autoComplete="off" spellCheck={false} autoFocus={!receipt} />
        </Field>
        <div className="field">
          <span className="field__label">Type <kbd>F3</kbd></span>
          <div className="segmented segmented--full" role="radiogroup" aria-label="Type de document">
            {DOC_TYPES.map(([key, label]) => (
              <button key={key} type="button" role="radio" aria-checked={head.doc_type === key} className={head.doc_type === key ? 'is-on' : ''}
                onClick={() => setHead((h) => ({ ...h, doc_type: key }))}>
                {label}
              </button>
            ))}
          </div>
        </div>
        <Field span={2} label={<>Fours. <kbd>F2</kbd></>} hint={supplierName || (isFacture ? 'Obligatoire pour une facture' : 'Code ou liste')} error={errors.supplier?.[0]}>
          <span className="recv__supplier">
            <input ref={supplierRef} className="recv__code" value={supplierCode} onChange={onSupplierCode} maxLength={12} placeholder="Code" aria-label="Code fournisseur" autoComplete="off" spellCheck={false} />
            <select value={head.supplier} onChange={onSupplierSelect} aria-label="Fournisseur">
              <option value="">{isFacture ? 'Choisir un fournisseur…' : 'Sans fournisseur'}</option>
              {suppliers?.map((x) => <option key={x.id} value={x.id}>{x.code ? `${x.code} · ` : ''}{x.name}</option>)}
            </select>
          </span>
        </Field>
        <Field label={isFacture ? 'N° de la facture' : 'N° du BL'} hint="Imprimé sur le papier" error={errors.supplier_ref?.[0]}>
          <input value={head.supplier_ref} maxLength={40} onChange={setH('supplier_ref')} placeholder="Ex. 218426" autoComplete="off" spellCheck={false} />
        </Field>
        <Field label="Date" error={errors.date?.[0]}>
          <input type="date" value={head.date} onChange={setH('date')} />
        </Field>
        <Field label="Échéance" hint="Facultatif" error={errors.due_date?.[0]}>
          <input type="date" value={head.due_date} min={head.date} onChange={setH('due_date')} />
        </Field>
      </section>

      {head.supplier && head.date && head.due_date && (
        <DeliveredProducts supplier={head.supplier} supplierName={supplierName} from={head.date} to={head.due_date}
          added={added} onAdd={addDelivered} />
      )}

      <article className="card card--flush">
        <div ref={pickerRef} className="recv__picker">
          <ProductPicker products={products} onPick={add} showPrice="purchase_price" autoFocus={false} />
          <span className="muted recv__pickerhint"><kbd>F12</kbd> Ajouter : nom, marque ou code-barres, puis Entrée</span>
        </div>
        {summaryLine && <p className="formerror" role="alert">{summaryLine}</p>}
        {lines.length === 0 ? (
          <Empty icon={PackageCheck} title="Aucun produit">Cherchez ou scannez chaque produit du papier, puis vérifiez son prix d’achat.</Empty>
        ) : (
          <div className="tablewrap">
            <table className="table invlines recv__grid">
              <thead>
                <tr>
                  <th>N°</th>
                  <th>Code</th>
                  <th>Désignation</th>
                  <th className="right">Stock</th>
                  <th className="right">PU achat HT</th>
                  <th className="right">TVA %</th>
                  <th className="right">PV TTC</th>
                  <th className="right">Qté</th>
                  <th className="right">Rem. %</th>
                  <th>Lot</th>
                  <th>Péremption</th>
                  <th className="right">S/Total HT</th>
                  <th><span className="sr-only">Retirer</span></th>
                </tr>
              </thead>
              <tbody>
                {lines.map((l, i) => (
                  <tr key={l.key} className={errors.line != null && Number(errors.line) === i ? 'is-bad' : ''}>
                    <td className="num muted">{i + 1}</td>
                    <td className="num muted">{l.product.barcode}</td>
                    <td><span className="invlines__prod"><strong>{l.product.name}</strong><small>{l.product.brand}</small></span></td>
                    <td className="right num">{l.stock ?? '—'}</td>
                    <td className="right">
                      <input className="cellinput cellinput--price num" type="number" min="0" step="0.001" inputMode="decimal" value={l.unit_price}
                        onChange={(e) => update(i, { unit_price: e.target.value })} aria-label={`Prix d’achat HT : ${l.product.name}`} />
                      {lineError(i, 'unit_price') && <small className="cellerror">{lineError(i, 'unit_price')}</small>}
                    </td>
                    <td className="right">
                      <input className="cellinput cellinput--qty num" type="number" min="0" max="100" step="0.01" inputMode="decimal" value={l.tva_rate}
                        onChange={(e) => update(i, { tva_rate: e.target.value })} aria-label={`TVA en % : ${l.product.name}`} />
                      {lineError(i, 'tva_rate') && <small className="cellerror">{lineError(i, 'tva_rate')}</small>}
                    </td>
                    <td className="right num nowrap muted">{l.product.sale_price != null ? price(l.product.sale_price) : '—'}</td>
                    <td className="right">
                      <input className="cellinput cellinput--qty num recv__qty" type="number" min="1" inputMode="numeric" value={l.quantity}
                        onChange={(e) => update(i, { quantity: e.target.value })} aria-label={`Quantité reçue : ${l.product.name}`} />
                      {lineError(i, 'quantity') && <small className="cellerror">{lineError(i, 'quantity')}</small>}
                    </td>
                    <td className="right">
                      <input className="cellinput cellinput--qty num" type="number" min="0" max="100" step="0.01" inputMode="decimal" value={l.discount} placeholder="0"
                        onChange={(e) => update(i, { discount: e.target.value })} aria-label={`Remise en % : ${l.product.name}`} />
                      {lineError(i, 'discount') && <small className="cellerror">{lineError(i, 'discount')}</small>}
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
                    <td className="right num nowrap"><strong>{price(lineHt(l) / 1000)}</strong></td>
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

      <section className="card recv__foot" aria-label="Totaux et validation">
        <Totals t={t} isFacture={isFacture} />
        <div className="recv__check">
          <Field label="Net à payer du papier (TTC)" hint="Pour vérifier la saisie" error={errors.paper_total?.[0]}>
            <input className="num" type="number" min="0" step="0.001" inputMode="decimal" value={head.paper_total} onChange={setH('paper_total')} placeholder="0.000" />
          </Field>
          <PaperCheck paper={head.paper_total} ttc={t.ttc} />
          <Field label="Note" hint="Facultatif">
            <input value={head.note} maxLength={200} onChange={setH('note')} />
          </Field>
        </div>
        <div className="recv__actions">
          {confirming ? (
            <div className="confirm confirm--stack" role="alertdialog" aria-label="Confirmer la validation">
              <p>
                Valider {docWord} ? {n(units)} unités entrent en stock, et le document ne sera plus modifiable.
                {gap != null && gap !== 0 && ` Attention : écart de ${price(Math.abs(gap) / 1000)} avec le papier.`}
              </p>
              <button className="btn btn--ghost" onClick={() => setConfirming(false)} disabled={busy}>Revenir</button>
              <button className="btn btn--primary" onClick={() => save(true)} disabled={busy} autoFocus>{busy ? 'Validation…' : 'Oui, valider'}</button>
            </div>
          ) : (
            <>
              <button className="btn btn--primary invoice-summary__go" onClick={() => setConfirming(true)} disabled={busy || lines.length === 0}>
                Valider la réception <kbd>F5</kbd>
              </button>
              <button className="btn" onClick={() => save(false)} disabled={busy || lines.length === 0}>
                {busy ? 'Enregistrement…' : 'Enregistrer le brouillon'}
              </button>
            </>
          )}
        </div>
      </section>
    </div>
  )
}
