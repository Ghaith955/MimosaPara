// Réception (bon de livraison ou facture fournisseur saisie) : document A4 imprimable, fabriqué dans le navigateur.
// En-tête (opérateur, fournisseur, N°, dates), lignes avec remise et sous-total, HT par taux de TVA, TVA, timbre, TTC.
const M = 14 // marge, mm
const W = 210 - 2 * M // 182 mm
const BOTTOM = 297 - 18
const GREEN = [31, 122, 77]
const INK = [27, 42, 36]
const MUTED = [110, 122, 116]
const LINE = [214, 222, 217]
const RED = [163, 54, 43]
const COLS = [ // [titre, largeur mm, alignement]
  ['Code', 27, 'left'], ['Désignation', 51, 'left'], ['PU HT', 20, 'right'], ['TVA', 12, 'right'],
  ['Qté', 11, 'right'], ['Rem.', 12, 'right'], ['Péremption', 22, 'left'], ['S/Total HT', 27, 'right'],
]

// Helvetica de jsPDF ne dessine pas les espaces fines : séparateur de milliers = espace simple.
const groupInt = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
const amount = (v) => {
  const neg = Number(v) < 0
  const [int, dec] = Math.abs(Number(v)).toFixed(3).split('.')
  return `${neg ? '-' : ''}${groupInt(int)},${dec}`
}
const pct = (v) => `${String(Number(v)).replace('.', ',')} %`
const day = (iso) => (iso ? iso.slice(0, 10).split('-').reverse().join('/') : '-')

function fit(doc, text, width) {
  if (doc.getTextWidth(text) <= width) return text
  let t = text
  while (t.length > 1 && doc.getTextWidth(`${t}...`) > width) t = t.slice(0, -1)
  return `${t.trimEnd()}...`
}

/** Construit le PDF à partir de GET /api/receipts/:id/ et des paramètres de la société. */
export async function buildReceiptPdf(r, company) {
  const { jsPDF } = await import('jspdf')
  const doc = new jsPDF({ unit: 'mm', format: 'a4' })
  const isFacture = r.doc_type === 'FACTURE'
  const t = r.totals
  let y = M

  const header = () => {
    doc.setFont('helvetica', 'bold').setFontSize(13).setTextColor(...GREEN)
    doc.text(company?.name || 'Mimosa Para', M, y + 5)
    doc.setFont('helvetica', 'normal').setFontSize(8.5).setTextColor(...MUTED)
    const info = [company?.address, company?.phone && `Tél. ${company.phone}`, company?.matricule_fiscal && `MF ${company.matricule_fiscal}`]
      .filter(Boolean).join('  ·  ')
    if (info) doc.text(fit(doc, info, W), M, y + 10)
    y += 16
  }

  const tableHead = () => {
    doc.setFillColor(...GREEN).rect(M, y, W, 7, 'F')
    doc.setFont('helvetica', 'bold').setFontSize(8.5).setTextColor(255, 255, 255)
    let x = M
    for (const [title, w, align] of COLS) {
      doc.text(title, align === 'right' ? x + w - 2 : x + 2, y + 4.8, { align })
      x += w
    }
    y += 7
    doc.setFont('helvetica', 'normal').setFontSize(8.5)
  }

  header()
  doc.setFont('helvetica', 'bold').setFontSize(15).setTextColor(...INK)
  doc.text(isFacture ? 'RÉCEPTION · FACTURE' : 'RÉCEPTION · BON DE LIVRAISON', M, y + 4)
  doc.setFontSize(11).setTextColor(...GREEN).text(r.number, M + W, y + 4, { align: 'right' })
  y += 11

  // Deux colonnes de renseignements, comme l'en-tête de saisie
  const left = [
    ['Fournisseur', r.supplier_name || 'Sans fournisseur'],
    [isFacture ? 'N° de facture' : 'N° du BL', r.supplier_ref || '-'],
    ['Opérateur', r.operator_name || '-'],
  ]
  const right = [
    ['Date', day(r.date)],
    ['Échéance', day(r.due_date)],
    ['Validé le', day(r.validated_at)],
  ]
  doc.setFont('helvetica', 'normal').setFontSize(9.5)
  for (let i = 0; i < left.length; i++) {
    const [k1, v1] = left[i]
    const [k2, v2] = right[i]
    doc.setTextColor(...MUTED).text(`${k1} :`, M, y)
    doc.setTextColor(...INK).text(fit(doc, String(v1), 70), M + 30, y)
    doc.setTextColor(...MUTED).text(`${k2} :`, M + 112, y)
    doc.setTextColor(...INK).text(String(v2), M + 135, y)
    y += 5.2
  }
  y += 4
  tableHead()

  r.lines.forEach((l, i) => {
    const h = 6.5
    if (y + h > BOTTOM) { doc.addPage(); y = M; header(); tableHead() }
    if (i % 2) doc.setFillColor(244, 248, 245).rect(M, y, W, h, 'F')
    const name = `${l.product_name}${l.lot_label || l.lot_number ? ` (lot ${l.lot_label || l.lot_number})` : ''}`
    const cells = [
      l.barcode || '-', name, amount(l.unit_price), pct(l.tva_rate), String(l.quantity),
      Number(l.discount) ? pct(l.discount) : '-', day(l.expiry_date), amount(l.subtotal),
    ]
    let x = M
    doc.setTextColor(...INK)
    COLS.forEach(([, w, align], k) => {
      doc.text(fit(doc, cells[k], w - 4), align === 'right' ? x + w - 2 : x + 2, y + 4.4, { align })
      x += w
    })
    y += h
  })
  doc.setDrawColor(...LINE).line(M, y, M + W, y)
  y += 6

  // Bas de document : HT par taux à gauche, totaux à droite
  const units = r.lines.reduce((s, l) => s + Number(l.quantity), 0)
  const rates = t.rates || []
  const right2 = [
    ['Total HT', t.total_ht],
    ['Mt TVA', t.total_tva],
    ...(isFacture ? [['Timbre fiscal', t.timbre]] : []),
    ['Total TTC', t.total_ttc, true],
    ...(r.paper_total != null ? [['Net à payer (papier)', r.paper_total, true]] : []),
  ]
  const need = Math.max(rates.length + 1, right2.length) * 6 + 18
  if (y + need > BOTTOM) { doc.addPage(); y = M; header() }
  const top = y
  doc.setFontSize(9.5).setFont('helvetica', 'bold').setTextColor(...INK).text('Base HT par taux de TVA', M, y)
  y += 6
  doc.setFont('helvetica', 'normal')
  for (const x of rates) {
    doc.setTextColor(...MUTED).text(`HT ${pct(x.rate)}`, M, y)
    doc.setTextColor(...INK).text(`${amount(x.ht)} DT`, M + 62, y, { align: 'right' })
    y += 6
  }
  doc.setTextColor(...MUTED).text(`${r.lines.length} ligne${r.lines.length > 1 ? 's' : ''} · ${units} unités`, M, y + 2)
  const leftEnd = y + 2

  y = top
  const bx = M + W - 92
  for (const [label, v, strong] of right2) {
    doc.setFont('helvetica', strong ? 'bold' : 'normal').setTextColor(...INK)
    doc.text(label, bx, y)
    doc.text(`${amount(v)} DT`, M + W, y, { align: 'right' })
    y += 6
  }
  if (r.paper_total != null) {
    const gap = Math.round((Number(r.paper_total) - Number(t.total_ttc)) * 1000) / 1000
    y += 2
    doc.setFont('helvetica', 'bold').setFontSize(10.5).setTextColor(...(gap === 0 ? GREEN : RED))
    doc.text(gap === 0 ? 'Conforme : le total correspond au papier' : `Écart avec le papier : ${amount(gap)} DT`, M + W, y, { align: 'right' })
  }
  y = Math.max(y, leftEnd)
  if (r.note) {
    y += 9
    doc.setFont('helvetica', 'normal').setFontSize(9).setTextColor(...MUTED)
    doc.text(fit(doc, `Note : ${r.note}`, W), M, y)
  }

  const pages = doc.getNumberOfPages()
  for (let p = 1; p <= pages; p++) {
    doc.setPage(p)
    doc.setFont('helvetica', 'normal').setFontSize(8).setTextColor(...MUTED)
    doc.text(`${company?.name || 'Mimosa Para'} · réception ${r.number}`, M, 297 - 10)
    doc.text(`Page ${p} / ${pages}`, M + W, 297 - 10, { align: 'right' })
  }
  return doc
}

const slug = (s) => (s || '').replace(/[^\w-]+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '')
export const receiptPdfName = (r) =>
  `reception_${slug(r.number)}${r.supplier_name ? `_${slug(r.supplier_name)}` : ''}${r.supplier_ref ? `_${slug(r.supplier_ref)}` : ''}.pdf`
