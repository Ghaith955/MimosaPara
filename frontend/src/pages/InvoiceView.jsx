import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, Download, PenLine, Printer } from 'lucide-react'
import { api } from '../lib/api'
import { n } from '../lib/format'
import { ErrorState, Field, Loader, Modal, useFetch, useToast } from '../components/ui'
import { ClientEditor } from './Clients'
import { ClientPicker } from './Invoices'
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
  const [editing, setEditing] = useState(false)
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
          {isAdmin && !inv.cancelled_at && (
            <button className="btn" onClick={() => setEditing(true)}><PenLine size={17} /> Modifier</button>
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
      {editing && <InvoiceEditor inv={inv} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); reload() }} />}
    </div>
  )
}

/** Admin : corrige le client et la note d'une facture émise. Les produits, prix et numéro ne changent pas. */
function InvoiceEditor({ inv, onClose, onSaved }) {
  const toast = useToast()
  const [client, setClient] = useState(inv.client)
  const [note, setNote] = useState(inv.note || '')
  const [fixing, setFixing] = useState(null)
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)

  async function openFix() {
    try {
      setFixing(await api.client(client.id))  // fiche complète : prénom, nom, MF non formaté
    } catch (err) {
      toast(err.message, 'danger')
    }
  }

  async function save(e) {
    e.preventDefault()
    setSaving(true)
    setErrors({})
    try {
      await api.updateInvoice(inv.id, { client: client?.id ?? null, note })
      toast(`Facture ${inv.number} modifiée`)
      onSaved()
    } catch (err) {
      setErrors(err.fields || {})
      toast(err.message, 'danger')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal title={`Modifier la facture ${inv.number}`} onClose={onClose} footer={(
      <>
        <button type="button" className="btn btn--ghost" onClick={onClose}>Annuler</button>
        <button className="btn btn--primary" form="invoice-edit" disabled={saving}>{saving ? 'Enregistrement…' : 'Enregistrer'}</button>
      </>
    )}>
      <form id="invoice-edit" className="form form--single" onSubmit={save}>
        <p className="muted">Les produits, les prix et le numéro ne changent pas. La modification est notée dans le journal d’audit.</p>
        <ClientPicker value={client} onChange={setClient} />
        {errors.client && <p className="formerror" role="alert">{[].concat(errors.client)[0]}</p>}
        {client && (
          <button type="button" className="textlink invoice-edit__fix" onClick={openFix}>
            <PenLine size={15} /> Corriger le nom ou le MF de ce client
          </button>
        )}
        <Field label="Note" hint="Facultatif" error={errors.note?.[0]}>
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} />
        </Field>
      </form>
      {fixing && (
        <ClientEditor client={fixing} onClose={() => setFixing(null)}
          onSaved={(c) => { setClient(c); setFixing(null) }} />
      )}
    </Modal>
  )
}
