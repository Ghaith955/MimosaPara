import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRightLeft, CheckCircle2, Download, Eye, FileSpreadsheet, Plus, Printer, TriangleAlert } from 'lucide-react'
import { api } from '../lib/api'
import { date, n, price } from '../lib/format'
import { Badge, Empty, ErrorState, Field, Loader, Modal, useFetch, useToast } from '../components/ui'
import { ReceiptLinesTable } from './Receipts'

const today = () => new Date().toLocaleDateString('en-CA')
const millimes = (v) => Math.round((Number(v) || 0) * 1000) // calcul en millimes entiers : pas d'écart d'arrondi

function GapBadge({ gap, matches }) {
  return matches ? <Badge tone="ok">Conforme</Badge> : <Badge tone="danger">Écart {price(gap)}</Badge>
}

/** Liste des factures fournisseur saisies (admin). */
export default function SupplierInvoices() {
  const [q, setQ] = useState('')
  const navigate = useNavigate()
  const { data, loading, error, reload } = useFetch(() => api.supplierInvoices({ q }), [q])

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Factures fournisseurs</h1>
          <p className="pagehead__sub">Regroupez les bons de livraison d’un fournisseur et comparez le total au net à payer de la facture papier</p>
        </div>
        <div className="pagehead__actions">
          <Link className="btn btn--primary" to="/factures-fournisseurs/nouvelle">
            <Plus size={17} /> Saisir une facture
          </Link>
        </div>
      </header>

      <div className="toolbar">
        <label className="search search--inline">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="N° de facture ou fournisseur…" aria-label="Rechercher une facture fournisseur" autoComplete="off" />
        </label>
      </div>

      <article className="card card--flush">
        {loading && !data ? (
          <Loader />
        ) : error ? (
          <ErrorState error={error} onRetry={reload} />
        ) : data.length === 0 ? (
          <Empty icon={FileSpreadsheet} title="Aucune facture fournisseur" action={<Link className="btn btn--primary" to="/factures-fournisseurs/nouvelle">Saisir une facture</Link>}>
            Saisissez la facture reçue d’un fournisseur et cochez les bons de livraison qu’elle couvre.
          </Empty>
        ) : (
          <div className="tablewrap">
            <table className="table">
              <thead>
                <tr>
                  <th>N° facture</th>
                  <th>Fournisseur</th>
                  <th>Date</th>
                  <th>Échéance</th>
                  <th className="right">BL</th>
                  <th className="right">Net à payer</th>
                  <th className="right">Total calculé</th>
                  <th>Contrôle</th>
                </tr>
              </thead>
              <tbody>
                {data.map((f) => (
                  <tr key={f.id} className="row-link" onClick={() => navigate(`/factures-fournisseurs/${f.id}`)}>
                    <td><Link to={`/factures-fournisseurs/${f.id}`} className="invnum num" onClick={(e) => e.stopPropagation()}>{f.number}</Link></td>
                    <td>{f.supplier_name}</td>
                    <td className="nowrap">{date(f.date)}</td>
                    <td className="nowrap">{date(f.due_date)}</td>
                    <td className="right num">{n(f.receipts.length)}</td>
                    <td className="right num">{price(f.paper_total)}</td>
                    <td className="right num">{price(f.computed_total)}</td>
                    <td><GapBadge gap={f.gap} matches={f.matches} /></td>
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

const yearRange = (y) => ({ from: `${y}-01-01`, to: `${y}-12-31` })
const periodLabel = ({ from, to }) => (from && to ? `du ${date(from)} au ${date(to)}` : from ? `depuis le ${date(from)}` : to ? `jusqu’au ${date(to)}` : 'sur toute la période')

/** Base HT par taux de TVA, additionnée sur les BL cochés (millimes). */
function sumRates(rows) {
  const acc = {}
  for (const r of rows) for (const x of r.rates || []) acc[Number(x.rate)] = (acc[Number(x.rate)] || 0) + millimes(x.ht)
  return Object.entries(acc).map(([rate, ht]) => ({ rate: Number(rate), ht })).sort((a, b) => a.rate - b.rate)
}

/** Détail d'un BL (double-clic dans l'ancien logiciel) : ses lignes et ses totaux. */
function ReceiptPeek({ id, onClose }) {
  const { data, loading, error } = useFetch(() => api.receipt(id), [id])
  return (
    <Modal wide title={data ? `${data.number}${data.supplier_ref ? ` · BL n° ${data.supplier_ref}` : ''}` : 'Bon de livraison'} onClose={onClose}
      footer={<button className="btn" onClick={onClose}>Fermer</button>}>
      {loading && !data ? <Loader /> : error ? <ErrorState error={error} /> : (
        <>
          <p className="muted">
            {data.supplier_name} · livré le {date(data.date)}{data.due_date ? ` · échéance le ${date(data.due_date)}` : ''}
            {data.operator_name ? ` · opérateur ${data.operator_name}` : ''}
          </p>
          <ReceiptLinesTable lines={data.lines} />
          <dl className="supinv__peektotals">
            {(data.totals.rates || []).map((r) => (
              <div key={r.rate}><dt>HT {Number(r.rate).toLocaleString('fr-FR')} %</dt><dd className="num">{price(r.ht)}</dd></div>
            ))}
            <div><dt>Mt TVA</dt><dd className="num">{price(data.totals.total_tva)}</dd></div>
            <div><dt>TTC</dt><dd className="num"><strong>{price(data.totals.total_ttc)}</strong></dd></div>
          </dl>
        </>
      )}
    </Modal>
  )
}

/** Saisie, comme l'écran « identité d'une facture » de l'ancien logiciel : fournisseur et exercice →
 *  les douze mois avec le montant pas encore facturé → les BL du mois cochés → migrer en une facture. */
export function NewSupplierInvoice() {
  const toast = useToast()
  const navigate = useNavigate()
  const { data: suppliers } = useFetch(api.suppliers)
  const { data: defaults } = useFetch(api.receiptDefaults)
  const [supplier, setSupplier] = useState('')
  const [code, setCode] = useState('')
  const [year, setYear] = useState(new Date().getFullYear())
  const [period, setPeriod] = useState(() => yearRange(new Date().getFullYear())) // BL livrés du … au …
  const [search, setSearch] = useState('')
  const [head, setHead] = useState({ number: '', date: today(), due_date: '', paper_total: '', note: '' })
  const [picked, setPicked] = useState(new Set())
  const [peek, setPeek] = useState(null)
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState(false)

  const { data: summary, reload: reloadMonths } = useFetch(
    () => (supplier ? api.supplierInvoiceMonths(supplier, year) : Promise.resolve(null)), [supplier, year],
  )
  const range = { date_from: period.from, date_to: period.to }
  const validRange = !period.from || !period.to || period.from <= period.to
  const { data: receipts, loading, error, reload } = useFetch(
    () => (supplier && validRange ? api.supplierInvoiceCandidates({ supplier, ...range }) : Promise.resolve([])),
    [supplier, period.from, period.to],
  )
  const { data: products, loading: productsLoading, reload: reloadProducts } = useFetch(
    () => (supplier && validRange ? api.supplierInvoiceProducts({ supplier, ...range }) : Promise.resolve([])),
    [supplier, period.from, period.to],
  )
  const isRange = (from, to) => period.from === from && period.to === to
  const current = summary?.months.find((m) => isRange(m.date_from, m.date_to))
  useEffect(() => { setPicked(new Set()); setConfirming(false) }, [supplier, period.from, period.to])
  useEffect(() => setConfirming(false), [head, picked])

  function chooseSupplier(id) {
    setSupplier(id)
    setCode(suppliers?.find((x) => String(x.id) === id)?.code || '')
  }

  function onCode(e) {
    const value = e.target.value.toUpperCase()
    setCode(value)
    const found = suppliers?.find((x) => x.code && x.code.toUpperCase() === value.trim())
    if (found) setSupplier(String(found.id))
  }

  const q = search.trim().toLowerCase()
  const rows = (receipts || []).filter((r) => !q || `${r.supplier_ref} ${r.number}`.toLowerCase().includes(q))
  const chosen = (receipts || []).filter((r) => picked.has(r.id))
  const timbre = millimes(defaults?.timbre_fiscal)
  const sum = (k) => chosen.reduce((s, r) => s + millimes(r[k]), 0)
  const blTotal = sum('total')
  const computed = chosen.length ? blTotal + timbre : 0
  const rates = sumRates(chosen)
  const hasPaper = head.paper_total !== ''
  const gap = millimes(head.paper_total) - computed
  const matches = hasPaper && chosen.length > 0 && gap === 0
  const toggle = (id) => setPicked((s) => { const t = new Set(s); t.has(id) ? t.delete(id) : t.add(id); return t })
  const allOn = rows.length > 0 && rows.every((r) => picked.has(r.id))
  const set = (k) => (e) => setHead((h) => ({ ...h, [k]: e.target.value }))
  const prodUnits = (products || []).reduce((t, p) => t + p.quantity, 0)
  const prodHt = (products || []).reduce((t, p) => t + millimes(p.total_ht), 0)

  async function save() {
    setBusy(true)
    setErrors({})
    try {
      const saved = await api.createSupplierInvoice({
        supplier: Number(supplier), number: head.number, date: head.date, due_date: head.due_date || null,
        paper_total: head.paper_total === '' ? null : head.paper_total, note: head.note, receipt_ids: [...picked],
      })
      toast(`Facture ${saved.number} enregistrée : ${n(saved.receipts.length)} BL migré${saved.receipts.length > 1 ? 's' : ''}`)
      navigate(`/factures-fournisseurs/${saved.id}`, { replace: true })
    } catch (er) {
      setErrors(er.fields || {})
      toast(er.message, 'danger')
      setBusy(false)
      setConfirming(false)
      if (er.fields?.receipt_ids) { reload(); reloadMonths(); reloadProducts() }
    }
  }

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <Link to="/factures-fournisseurs" className="textlink backlink"><ArrowLeft size={15} /> Factures fournisseurs</Link>
          <h1>Facturation des bons de livraison</h1>
          <p className="pagehead__sub">Tapez le fournisseur et la période : ses BL et tous les produits livrés s’affichent. Cochez les BL puis migrez-les en une facture</p>
        </div>
      </header>

      <section className="card supinv__head" aria-label="Fournisseur et exercice">
        <Field label="Code fournisseur" error={errors.supplier?.[0]}>
          <span className="recv__supplier">
            <input className="recv__code" value={code} onChange={onCode} maxLength={12} placeholder="Code" aria-label="Code fournisseur" autoComplete="off" spellCheck={false} autoFocus />
            <select value={supplier} onChange={(e) => chooseSupplier(e.target.value)} aria-label="Fournisseur">
              <option value="">Choisir un fournisseur…</option>
              {suppliers?.map((x) => <option key={x.id} value={x.id}>{x.code ? `${x.code} · ` : ''}{x.name}</option>)}
            </select>
          </span>
        </Field>
        <Field label="Exercice">
          <select value={year} onChange={(e) => { const y = Number(e.target.value); setYear(y); setPeriod(yearRange(y)) }}>
            {(summary?.years || [year]).map((y) => <option key={y} value={y}>{y}</option>)}
          </select>
        </Field>
        <Field label="Date (du)" hint="Livrés à partir du" error={validRange ? null : 'La date doit être avant l’échéance.'}>
          <input type="date" value={period.from} max={period.to || undefined} onChange={(e) => setPeriod((p) => ({ ...p, from: e.target.value }))} />
        </Field>
        <Field label="Échéance (au)" hint="Jusqu’au, inclus">
          <input type="date" value={period.to} min={period.from || undefined} onChange={(e) => setPeriod((p) => ({ ...p, to: e.target.value }))} />
        </Field>
        <Field label="Recherche" hint="N° du BL">
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Ex. 218426" autoComplete="off" spellCheck={false} />
        </Field>
      </section>

      {!supplier ? (
        <article className="card"><Empty icon={FileSpreadsheet} title="Choisissez un fournisseur">Tapez son code ou choisissez-le dans la liste : ses BL pas encore facturés apparaissent mois par mois.</Empty></article>
      ) : (
        <div className="supinv__layout">
          <article className="card card--flush supinv__monthtable">
            <table className="table">
              <thead><tr><th>Mois</th><th className="right">BL</th><th className="right">Montant</th></tr></thead>
              <tbody>
                {(summary?.months || []).map((m) => (
                  <tr key={m.month} className={`row-link ${current === m ? 'is-on' : ''} ${m.count ? '' : 'is-empty'}`}
                    onClick={() => setPeriod(current === m ? yearRange(year) : { from: m.date_from, to: m.date_to })} aria-selected={current === m}>
                    <td>{m.label}</td>
                    <td className="right num">{m.count || ''}</td>
                    <td className="right num nowrap">{m.count ? price(m.total) : ''}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className={`row-link ${isRange(yearRange(year).from, yearRange(year).to) ? 'is-on' : ''}`} onClick={() => setPeriod(yearRange(year))}>
                  <th>Total {year}</th><th className="right num">{n(summary?.count || 0)}</th><th className="right num nowrap">{price(summary?.total || 0)}</th>
                </tr>
              </tfoot>
            </table>
          </article>

          <div className="supinv__right">
          <article className="card card--flush">
            {errors.receipt_ids && <p className="formerror" role="alert">{[].concat(errors.receipt_ids)[0]}</p>}
            {loading && !receipts ? (
              <Loader />
            ) : error ? (
              <ErrorState error={error} onRetry={reload} />
            ) : rows.length === 0 ? (
              <Empty icon={FileSpreadsheet} title={`Aucun BL à facturer ${periodLabel(period)}`}>
                Les BL déjà migrés et les factures saisies directement n’apparaissent pas ici.
              </Empty>
            ) : (
              <div className="tablewrap">
                <table className="table supinv__bls">
                  <thead>
                    <tr>
                      <th><input type="checkbox" checked={allOn} aria-label="Tout cocher"
                        onChange={() => setPicked((s) => { const t = new Set(s); rows.forEach((r) => (allOn ? t.delete(r.id) : t.add(r.id))); return t })} /></th>
                      <th>Date</th>
                      <th>Échéance</th>
                      <th>N°</th>
                      <th>Bon</th>
                      <th className="right">Mt base HT</th>
                      <th className="right">TVA</th>
                      <th className="right">Montant TTC</th>
                      <th><span className="sr-only">Détail</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.id} className={`row-link ${picked.has(r.id) ? 'is-on' : ''}`} onClick={() => toggle(r.id)} onDoubleClick={() => setPeek(r.id)}>
                        <td><input type="checkbox" checked={picked.has(r.id)} onChange={() => toggle(r.id)} onClick={(e) => e.stopPropagation()} aria-label={`Cocher le BL ${r.supplier_ref || r.number}`} /></td>
                        <td className="nowrap">{date(r.date)}</td>
                        <td className="nowrap">{date(r.due_date) || '—'}</td>
                        <td className="num"><strong>{r.supplier_ref || '—'}</strong></td>
                        <td className="num muted">{r.number}</td>
                        <td className="right num nowrap">{price(r.total_ht)}</td>
                        <td className="right num nowrap">{price(r.total_tva)}</td>
                        <td className="right num nowrap"><strong>{price(r.total)}</strong></td>
                        <td className="right">
                          <button type="button" className="iconbtn" onClick={(e) => { e.stopPropagation(); setPeek(r.id) }} aria-label={`Voir le détail du BL ${r.supplier_ref || r.number}`} title="Voir le détail">
                            <Eye size={16} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>

          <article className="card card--flush" aria-label="Produits livrés sur la période">
            <header className="supinv__prodhead">
              <h2>Produits livrés {periodLabel(period)}</h2>
              <span className="muted">{n(products?.length || 0)} produit{products?.length > 1 ? 's' : ''} · {n(prodUnits)} unités · {price(prodHt / 1000)} HT</span>
            </header>
            {productsLoading && !products ? <Loader /> : !products?.length ? (
              <p className="muted supinv__note">Aucun produit livré sur cette période (BL pas encore facturés).</p>
            ) : (
              <div className="tablewrap">
                <table className="table supinv__bls">
                  <thead>
                    <tr>
                      <th>Code</th><th>Désignation</th><th className="right">Qté</th>
                      <th className="right">PU moyen HT</th><th className="right">Montant HT</th><th>BL</th>
                    </tr>
                  </thead>
                  <tbody>
                    {products.map((p) => (
                      <tr key={p.product}>
                        <td className="num muted">{p.barcode}</td>
                        <td><span className="cellstack"><strong>{p.name}</strong><small className="muted">{p.brand}</small></span></td>
                        <td className="right num"><strong>{n(p.quantity)}</strong></td>
                        <td className="right num nowrap">{price(p.avg_price)}</td>
                        <td className="right num nowrap">{price(p.total_ht)}</td>
                        <td className="num muted">{p.bl.join(', ')}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>
          </div>
        </div>
      )}

      {supplier && (
        <section className="card supinv__foot" aria-label="Facture à créer">
          <dl className="recv__rates" aria-label="Base HT par taux de TVA des BL cochés">
            {rates.length === 0 ? <div><dt>Base HT</dt><dd className="num">{price(0)}</dd></div> : rates.map((r) => (
              <div key={r.rate}><dt>Base TVA {r.rate.toLocaleString('fr-FR')} %</dt><dd className="num">{price(r.ht / 1000)}</dd></div>
            ))}
          </dl>
          <dl className="recv__sums">
            <div><dt>Total HT</dt><dd className="num">{price(sum('total_ht') / 1000)}</dd></div>
            <div><dt>Mt TVA</dt><dd className="num">{price(sum('total_tva') / 1000)}</dd></div>
            <div><dt>Timbre</dt><dd className="num">{chosen.length ? price(timbre / 1000) : '—'}</dd></div>
            <div className="is-grand"><dt>TTC</dt><dd className="num">{price(computed / 1000)}</dd></div>
          </dl>
          <div className="supinv__migrate">
            <dl className="recv__sums">
              <div><dt>BL à migrer</dt><dd className="num">{n(chosen.length)}</dd></div>
              <div><dt>Mt à migrer</dt><dd className="num">{price(computed / 1000)}</dd></div>
            </dl>
            <div className="supinv__fields">
              <Field label="N° de la facture" error={errors.number?.[0]}>
                <input value={head.number} maxLength={40} onChange={set('number')} placeholder="Ex. FA-1130" autoComplete="off" />
              </Field>
              <Field label="Date" error={errors.date?.[0]}>
                <input type="date" value={head.date} onChange={set('date')} />
              </Field>
              <Field label="Échéance" error={errors.due_date?.[0]}>
                <input type="date" value={head.due_date} min={head.date} onChange={set('due_date')} />
              </Field>
              <Field label="Net à payer du papier" error={errors.paper_total?.[0]}>
                <input className="num" type="number" min="0" step="0.001" inputMode="decimal" value={head.paper_total} onChange={set('paper_total')} placeholder="0.000" />
              </Field>
            </div>
          </div>
          <div className="recv__actions">
            <div className={`supinv__check ${matches ? 'is-ok' : hasPaper && chosen.length ? 'is-bad' : ''}`} role="status">
              {matches ? (
                <><CheckCircle2 size={18} /> Les totaux correspondent</>
              ) : hasPaper && chosen.length ? (
                <><TriangleAlert size={18} /> Écart de {price(Math.abs(gap) / 1000)} : {gap > 0 ? 'le papier est plus élevé' : 'le total calculé est plus élevé'}</>
              ) : (
                <>Cochez les BL et indiquez le net à payer du papier</>
              )}
            </div>
            <Field label="Note" hint="Facultatif">
              <input value={head.note} maxLength={200} onChange={set('note')} />
            </Field>
            {confirming ? (
              <div className="confirm confirm--stack" role="alertdialog" aria-label="Confirmer la migration">
                <p>
                  {matches ? `Migrer ${n(chosen.length)} BL en la facture ${head.number} ?`
                    : `Les totaux ne correspondent pas (écart ${price(Math.abs(gap) / 1000)}). Migrer quand même ? L’écart sera gardé dans le journal.`}
                </p>
                <button className="btn btn--ghost" onClick={() => setConfirming(false)} disabled={busy}>Revenir</button>
                <button className="btn btn--primary" onClick={save} disabled={busy}>{busy ? 'Migration…' : 'Oui, migrer'}</button>
              </div>
            ) : (
              <button className="btn btn--primary invoice-summary__go" onClick={() => setConfirming(true)}
                disabled={busy || chosen.length === 0 || !head.number.trim() || !hasPaper}>
                <ArrowRightLeft size={17} /> {matches ? 'Migrer en facture' : 'Migrer avec écart'}
              </button>
            )}
          </div>
        </section>
      )}

      {peek && <ReceiptPeek id={peek} onClose={() => setPeek(null)} />}
    </div>
  )
}

async function makePdf(inv) {
  const [company, { buildSupplierInvoicePdf, supplierInvoicePdfName }] = await Promise.all([
    api.companySettings().catch(() => null), import('../lib/supplierInvoicePdf'),
  ])
  return { pdf: await buildSupplierInvoicePdf(inv, company), name: supplierInvoicePdfName(inv) }
}

/** Facture enregistrée : BL couverts, totaux et écart, PDF. La supprimer libère ses BL. */
export function SupplierInvoiceView() {
  const { id } = useParams()
  const toast = useToast()
  const navigate = useNavigate()
  const { data, loading, error, reload } = useFetch(() => api.supplierInvoice(id), [id])
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const units = useMemo(() => (data?.receipts || []).reduce((s, r) => s + r.units, 0), [data])

  if (loading && !data) return <Loader variant="page" />
  if (error) return <ErrorState error={error} onRetry={reload} />

  async function download() {
    try {
      const { pdf, name } = await makePdf(data)
      pdf.save(name)
    } catch (er) {
      toast(er.message || 'PDF impossible à créer', 'danger')
    }
  }

  async function print() {
    try {
      const { pdf } = await makePdf(data)
      pdf.autoPrint()
      window.open(pdf.output('bloburl'), '_blank')
    } catch (er) {
      toast(er.message || 'Impression impossible', 'danger')
    }
  }

  async function remove() {
    setBusy(true)
    try {
      await api.deleteSupplierInvoice(data.id)
      toast(`Facture ${data.number} supprimée : ses bons sont de nouveau à facturer`)
      navigate('/factures-fournisseurs', { replace: true })
    } catch (er) {
      toast(er.message, 'danger')
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <Link to="/factures-fournisseurs" className="textlink backlink"><ArrowLeft size={15} /> Factures fournisseurs</Link>
          <h1 className="num">{data.number}</h1>
          <p className="pagehead__sub">
            {data.supplier_name} · facture du {date(data.date)}{data.due_date ? ` · échéance le ${date(data.due_date)}` : ''}
          </p>
        </div>
        <div className="pagehead__actions">
          <GapBadge gap={data.gap} matches={data.matches} />
          <button className="btn" onClick={print}><Printer size={16} /> Imprimer</button>
          <button className="btn" onClick={download}><Download size={16} /> PDF</button>
        </div>
      </header>

      <div className="invoice-editor">
        <article className="card card--flush">
          <div className="tablewrap">
            <table className="table">
              <thead>
                <tr><th>Bon</th><th>N° BL fournisseur</th><th>Livré le</th><th>Échéance</th><th className="right">Total HT</th><th className="right">Total TTC</th></tr>
              </thead>
              <tbody>
                {data.receipts.map((r) => (
                  <tr key={r.id} className="row-link" onClick={() => navigate(`/receptions/${r.id}`)}>
                    <td><Link to={`/receptions/${r.id}`} className="invnum num" onClick={(e) => e.stopPropagation()}>{r.number}</Link></td>
                    <td className="num">{r.supplier_ref || <span className="muted">—</span>}</td>
                    <td className="nowrap">{date(r.date)}</td>
                    <td className="nowrap">{date(r.due_date)}</td>
                    <td className="right num nowrap">{price(r.total_ht)}</td>
                    <td className="right num nowrap">{price(r.total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {data.note && <p className="muted supinv__note">{data.note}</p>}
        </article>

        <aside className="card invoice-summary">
          <dl className="invoice-summary__total">
            <div><dt>BL</dt><dd className="num">{n(data.receipts.length)}</dd></div>
            <div><dt>Unités reçues</dt><dd className="num">{n(units)}</dd></div>
            {(data.rates || []).map((r) => (
              <div key={r.rate}><dt>Base TVA {Number(r.rate).toLocaleString('fr-FR')} %</dt><dd className="num">{price(r.ht)}</dd></div>
            ))}
            <div><dt>Total HT</dt><dd className="num">{price(data.total_ht)}</dd></div>
            <div><dt>TVA</dt><dd className="num">{price(data.total_tva)}</dd></div>
            <div><dt>Timbre fiscal</dt><dd className="num">{price(data.timbre)}</dd></div>
            <div><dt>Total calculé (TTC)</dt><dd className="num">{price(data.computed_total)}</dd></div>
            <div><dt>Net à payer du papier</dt><dd className="num">{price(data.paper_total)}</dd></div>
            <div className="is-grand"><dt>Écart</dt><dd className="num">{price(data.gap)}</dd></div>
          </dl>
          <div className={`supinv__check ${data.matches ? 'is-ok' : 'is-bad'}`} role="status">
            {data.matches ? <><CheckCircle2 size={18} /> Les totaux correspondent</> : <><TriangleAlert size={18} /> Les totaux ne correspondent pas</>}
          </div>
          {confirming ? (
            <div className="confirm confirm--stack" role="alertdialog" aria-label="Confirmer la suppression">
              <p>Supprimer cette facture ? Ses bons de livraison redeviennent « à facturer ». Le stock ne change pas.</p>
              <button className="btn btn--ghost" onClick={() => setConfirming(false)} disabled={busy}>Revenir</button>
              <button className="btn btn--danger-ghost" onClick={remove} disabled={busy}>{busy ? 'Suppression…' : 'Oui, supprimer'}</button>
            </div>
          ) : (
            <button className="btn btn--danger-ghost" onClick={() => setConfirming(true)}>Supprimer la facture</button>
          )}
        </aside>
      </div>
    </div>
  )
}
