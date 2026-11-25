import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, Download, Printer } from 'lucide-react'
import { api } from '../lib/api'
import { n } from '../lib/format'
import { ErrorState, Loader, useFetch, useToast } from '../components/ui'
import InvoiceSheet from '../components/InvoiceSheet'
import { buildInvoicePdf } from '../lib/invoicePdf'
import { useUser } from '../lib/user'

export default function InvoiceView() {
  const { id } = useParams()
  const toast = useToast()
  const { isAdmin } = useUser()
  const { data: inv, loading, error, reload } = useFetch(() => api.invoice(id), [id])
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [exporting, setExporting] = useState(false)
  const sheet = useRef(null)

  async function exportPdf() {
    setExporting(true)
    try {
      const pdf = await buildInvoicePdf(sheet.current)
      pdf.save(`${inv.number}.pdf`)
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

  return (
    <div className="page">
      <header className="pagehead noprint">
        <div>
          <Link to="/factures" className="textlink backlink"><ArrowLeft size={15} /> Factures</Link>
          <h1 className="num">{inv.number}</h1>
        </div>
        <div className="pagehead__actions">
          {isAdmin && !inv.cancelled_at && !confirming && (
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

      <InvoiceSheet inv={inv} sheetRef={sheet} />
    </div>
  )
}
