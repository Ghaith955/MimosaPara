import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, Download, Printer } from 'lucide-react'
import { api } from '../lib/api'
import { amountInWords, n, price } from '../lib/format'
import { ErrorState, Loader, useFetch, useToast } from '../components/ui'

const longDate = (d) => new Date(d).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' })
const time = (d) => new Date(d).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })

/** Fichier PDF A4 de la facture, dessiné depuis la page elle-même (marche sans boîte d'impression). */
async function downloadPdf(sheet, filename) {
  const [{ default: html2canvas }, { jsPDF }] = await Promise.all([import('html2canvas'), import('jspdf')])
  sheet.classList.add('is-capturing')
  try {
    const canvas = await html2canvas(sheet, { scale: 2, backgroundColor: '#ffffff', useCORS: true })
    const pdf = new jsPDF({ unit: 'mm', format: 'a4' })
    const margin = 14
    const w = 210 - margin * 2
    const pageH = 297 - margin * 2
    const h = (canvas.height * w) / canvas.width
    const img = canvas.toDataURL('image/jpeg', 0.92) // JPEG : quelques centaines de Ko au lieu de plusieurs Mo
    // Une longue facture continue sur les pages suivantes.
    for (let y = 0; y < h; y += pageH) {
      if (y > 0) pdf.addPage()
      pdf.addImage(img, 'JPEG', margin, margin - y, w, h)
    }
    pdf.save(filename)
  } finally {
    sheet.classList.remove('is-capturing')
  }
}

export default function InvoiceView() {
  const { id } = useParams()
  const toast = useToast()
  const { data: inv, loading, error, reload } = useFetch(() => api.invoice(id), [id])
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [exporting, setExporting] = useState(false)
  const sheet = useRef(null)

  async function exportPdf() {
    setExporting(true)
    try {
      await downloadPdf(sheet.current, `${inv.number}.pdf`)
    } catch (err) {
      toast(`PDF impossible : ${err.message}`, 'danger')
    } finally {
      setExporting(false)
    }
  }

  async function cancel() {
    setBusy(true)
    try {
      await api.cancelInvoice(id)
      toast('Facture annulée, les produits sont revenus en stock')
      setConfirming(false)
      reload()
    } catch (err) {
      toast(err.message, 'danger')
    } finally {
      setBusy(false)
    }
  }

  if (loading && !inv) return <Loader />
  if (error) return <ErrorState error={error} onRetry={reload} />

  const { shop } = inv
  return (
    <div className="page">
      <header className="pagehead noprint">
        <div>
          <Link to="/factures" className="textlink backlink"><ArrowLeft size={15} /> Factures</Link>
          <h1 className="num">{inv.number}</h1>
        </div>
        <div className="pagehead__actions">
          {!inv.cancelled_at && !confirming && (
            <button className="btn btn--danger-ghost" onClick={() => setConfirming(true)}>Annuler la facture</button>
          )}
          <button className="btn" onClick={() => window.print()}>
            <Printer size={17} /> Imprimer
          </button>
          <button className="btn btn--primary" onClick={exportPdf} disabled={exporting}>
            <Download size={17} /> {exporting ? 'Préparation…' : 'Télécharger le PDF'}
          </button>
        </div>
      </header>

      {confirming && (
        <div className="card confirm noprint" role="alertdialog" aria-label="Confirmer l’annulation">
          <p>Annuler la facture {inv.number} ? Les {n(inv.items)} articles reviennent en stock. La facture reste dans la liste, marquée « Annulée ».</p>
          <button className="btn btn--ghost" onClick={() => setConfirming(false)} autoFocus>Garder la facture</button>
          <button className="btn btn--danger" onClick={cancel} disabled={busy}>{busy ? 'Annulation…' : 'Oui, annuler'}</button>
        </div>
      )}

      <article ref={sheet} className={`invoice ${inv.cancelled_at ? 'is-cancelled' : ''}`}>
        <header className="invoice__head">
          <div className="invoice__shop">
            <strong>{shop.name}</strong>
            {shop.address && <span>{shop.address}</span>}
            {shop.phone && <span>Tél. {shop.phone}</span>}
            {shop.tax_id && <span>MF : {shop.tax_id}</span>}
          </div>
          <div className="invoice__meta">
            <h2>Facture</h2>
            <dl>
              <div><dt>N°</dt><dd className="num">{inv.number}</dd></div>
              <div><dt>Date</dt><dd>{longDate(inv.created_at)}, {time(inv.created_at)}</dd></div>
              <div><dt>Client</dt><dd>{inv.customer_name || 'Client comptoir'}</dd></div>
            </dl>
          </div>
        </header>

        {inv.cancelled_at && (
          <p className="invoice__stamp">Annulée le {longDate(inv.cancelled_at)}</p>
        )}

        <table className="invoice__lines">
          <thead>
            <tr>
              <th>Désignation</th>
              <th className="right">Qté</th>
              <th className="right">P.U. TTC</th>
              <th className="right">Total TTC</th>
            </tr>
          </thead>
          <tbody>
            {inv.lines.map((l) => (
              <tr key={l.id}>
                <td>
                  <strong>{l.product_name}</strong>
                  <small>{l.product_brand}{l.barcode ? ` · ${l.barcode}` : ''}</small>
                </td>
                <td className="right num">{n(l.quantity)}</td>
                <td className="right num">{price(l.unit_price)}</td>
                <td className="right num">{price(l.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <div className="invoice__foot">
          <p className="invoice__words">
            Arrêtée la présente facture à la somme de : <strong>{amountInWords(inv.total)}</strong>
          </p>
          <dl className="invoice__total">
            <div><dt>Articles</dt><dd className="num">{n(inv.items)}</dd></div>
            <div className="is-grand"><dt>Total TTC</dt><dd className="num">{price(inv.total)}</dd></div>
          </dl>
        </div>

        {inv.note && <p className="invoice__note">{inv.note}</p>}
        <p className="invoice__thanks">Merci de votre visite.</p>
      </article>
    </div>
  )
}
