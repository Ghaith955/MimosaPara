import { amountInWords, n, price } from '../lib/format'

const longDate = (d) => new Date(d).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' })
const time = (d) => new Date(d).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
const rate = (r) => `${Number(r).toLocaleString('fr-FR')} %`
const QR_CODE_MM = 31 // côté du code imprimé, marge blanche non comprise (exigence : 30 mm minimum)
const qrSize = (qr) => `${((QR_CODE_MM * (qr.modules + 2 * qr.border)) / qr.modules).toFixed(1)}mm`

/** La feuille A4 de la facture : même rendu à l'écran, à l'impression et dans le PDF. */
export default function InvoiceSheet({ inv, sheetRef }) {
  const { company, client, totals, qr } = inv
  const mixedRates = totals.rates.length > 1
  const tva = company.show_tva // réglage admin : sans TVA, prix et total TTC seulement

  return (
    <article ref={sheetRef} className={`invoice ${inv.cancelled_at ? 'is-cancelled' : ''}`}>
      {/* À l'impression, l'en-tête et le pied vides de ce tableau se répètent sur chaque page :
          14 mm de marge en haut et en bas de toutes les pages, sans marge @page (donc sans date ni adresse web). */}
      <table className="invoice__frame" role="presentation">
        <thead><tr><td><div className="invoice__gap" /></td></tr></thead>
        <tfoot><tr><td><div className="invoice__gap" /></td></tr></tfoot>
        <tbody><tr><td className="invoice__body">
          <header className="invoice__head">
            <div className="invoice__shop">
              <strong>{company.name}</strong>
              {company.address && <span>{company.address}</span>}
              {company.phone && <span>Tél. {company.phone}</span>}
              {company.matricule_fiscal && <span className="num">MF : {company.matricule_fiscal}</span>}
            </div>
            <div className="invoice__meta">
              <h2>Facture</h2>
              <dl>
                <div><dt>N°</dt><dd className="num">{inv.number}</dd></div>
                <div><dt>Date</dt><dd>{longDate(inv.created_at)}, {time(inv.created_at)}</dd></div>
              </dl>
            </div>
          </header>

          <section className="invoice__client" aria-label="Client">
            <span className="invoice__label">Client</span>
            {client ? (
              <>
                <strong>{client.full_name}</strong>
                <span className="num">N° client : {client.number}</span>
                {client.matricule_fiscal && <span className="num">MF : {client.matricule_fiscal}</span>}
              </>
            ) : (
              <strong>Client comptoir</strong>
            )}
          </section>

          {inv.cancelled_at && <p className="invoice__stamp">Annulée le {longDate(inv.cancelled_at)}</p>}

          <table className="invoice__lines">
            <thead>
              <tr>
                <th>Désignation</th>
                <th className="right">Qté</th>
                <th className="right">P.U. TTC</th>
                {tva && <th className="right">TVA</th>}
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
                  {tva && <td className="right num">{rate(l.tva_rate)}</td>}
                  <td className="right num">{price(l.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="invoice__foot">
            <p className="invoice__words">
              Arrêtée la présente facture à la somme de : <strong>{amountInWords(totals.ttc)}</strong>
            </p>
            <dl className="invoice__total">
              <div><dt>Articles</dt><dd className="num">{n(inv.items)}</dd></div>
              {tva && (
                <>
                  <div><dt>Total HT</dt><dd className="num">{price(totals.ht)}</dd></div>
                  {mixedRates ? (
                    totals.rates.map((r) => (
                      <div key={r.rate}><dt>TVA {rate(r.rate)}</dt><dd className="num">{price(r.tva)}</dd></div>
                    ))
                  ) : (
                    <div><dt>TVA {totals.rates[0] ? rate(totals.rates[0].rate) : ''}</dt><dd className="num">{price(totals.tva)}</dd></div>
                  )}
                </>
              )}
              <div className="is-grand"><dt>Total TTC</dt><dd className="num">{price(totals.ttc)}</dd></div>
            </dl>
          </div>

          <footer className="invoice__end">
            <div className="invoice__endtext">
              {inv.note && <p className="invoice__note">{inv.note}</p>}
              <p className="invoice__thanks">Merci de votre visite.</p>
            </div>
            {qr && (
              <img className="invoice__qr" src={qr.image} alt={`QR code de la facture ${inv.number}`} width="140" height="140"
                style={{ width: qrSize(qr), height: qrSize(qr) }} />
            )}
          </footer>
        </td></tr></tbody>
      </table>
    </article>
  )
}
