// Facture fournisseur : récapitulatif A4 imprimable (texte vectoriel, fabriqué dans le navigateur, sans Internet).
// Liste des bons de livraison regroupés, totaux HT / TVA / TTC, timbre fiscal, net à payer du papier et écart.
const M = 14 // marge, mm
const W = 210 - 2 * M // 182 mm
const BOTTOM = 297 - 18
const GREEN = [31, 122, 77]
const INK = [27, 42, 36]
const MUTED = [110, 122, 116]
const LINE = [214, 222, 217]
const RED = [163, 54, 43]
const COLS = [ // [titre, largeur mm, alignement]
  ['Bon', 26, 'left'], ['N° fournisseur', 30, 'left'], ['Date', 22, 'left'], ['Échéance', 22, 'left'],
  ['HT (DT)', 28, 'right'], ['TVA (DT)', 24, 'right'], ['TTC (DT)', 30, 'right'],
]

// Helvetica de jsPDF ne dessine pas les espaces fines : séparateur de milliers = espace simple.
const groupInt = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
const amount = (v) => {
  const neg = Number(v) < 0
  const [int, dec] = Math.abs(Number(v)).toFixed(3).split('.')
  return `${neg ? '-' : ''}${groupInt(int)},${dec}`
}
const day = (iso) => (iso ? iso.slice(0, 10).split('-').reverse().join('/') : '-')

function fit(doc, text, width) {
  if (doc.getTextWidth(text) <= width) return text
  let t = text
  while (t.length > 1 && doc.getTextWidth(`${t}...`) > width) t = t.slice(0, -1)
  return `${t.trimEnd()}...`
}

/** Construit le PDF à partir de GET /api/supplier-invoices/:id/ et des paramètres de la société. */
export async function buildSupplierInvoicePdf(inv, company) {
  const { jsPDF } = await import('jspdf')
  const doc = new jsPDF({ unit: 'mm', format: 'a4' })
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
  }

  const newPage = () => {
    doc.addPage()
    y = M
    header()
    tableHead()
  }

  header()
  doc.setFont('helvetica', 'bold').setFontSize(15).setTextColor(...INK)
  doc.text('FACTURE FOURNISSEUR', M, y + 4)
  doc.setFont('helvetica', 'normal').setFontSize(9.5).setTextColor(...INK)
  y += 11
  const facts = [
    ['Fournisseur', inv.supplier_name],
    ['N° de facture', inv.number],
    ['Date', day(inv.date)],
    ['Échéance', day(inv.due_date)],
  ]
  for (const [k, v] of facts) {
    doc.setTextColor(...MUTED).text(`${k} :`, M, y)
    doc.setTextColor(...INK).text(fit(doc, String(v ?? '-'), W - 32), M + 30, y)
    y += 5.2
  }
  y += 3
  doc.setFont('helvetica', 'bold').setFontSize(10).setTextColor(...INK)
  doc.text(`Bons de livraison regroupés (${inv.receipts.length})`, M, y)
  y += 3
  tableHead()

  doc.setFont('helvetica', 'normal').setFontSize(8.5)
  inv.receipts.forEach((r, i) => {
    if (y + 6.5 > BOTTOM - 40) newPage()
    if (i % 2) doc.setFillColor(244, 248, 245).rect(M, y, W, 6.5, 'F')
    const cells = [r.number, r.supplier_ref || '-', day(r.date), day(r.due_date), amount(r.total_ht), amount(r.total_tva), amount(r.total)]
    let x = M
    doc.setTextColor(...INK)
    COLS.forEach(([, w, align], k) => {
      doc.text(fit(doc, cells[k], w - 4), align === 'right' ? x + w - 2 : x + 2, y + 4.4, { align })
      x += w
    })
    y += 6.5
  })
  doc.setDrawColor(...LINE).line(M, y, M + W, y)
  y += 6

  // Récapitulatif à droite
  const gap = Number(inv.gap)
  const rows = [
    ['Total HT', inv.total_ht],
    ['TVA', inv.total_tva],
    ['Total TTC des bons', Number(inv.computed_total) - Number(inv.timbre)],
    ['Timbre fiscal', inv.timbre],
    ['Total calculé', inv.computed_total, true],
    ['Net à payer (facture papier)', inv.paper_total, true],
  ]
  if (y + rows.length * 6 + 16 > BOTTOM) { doc.addPage(); y = M; header() }
  const bx = M + W - 92
  doc.setFontSize(9.5)
  for (const [label, v, strong] of rows) {
    doc.setFont('helvetica', strong ? 'bold' : 'normal').setTextColor(...INK)
    doc.text(label, bx, y)
    doc.text(`${amount(v)} DT`, M + W, y, { align: 'right' })
    y += 6
  }
  doc.setDrawColor(...LINE).line(bx, y - 3.5, M + W, y - 3.5)
  y += 2
  doc.setFont('helvetica', 'bold').setFontSize(10.5).setTextColor(...(gap === 0 ? GREEN : RED))
  doc.text(gap === 0 ? 'Conforme : les totaux correspondent' : `Écart : ${amount(gap)} DT`, M + W, y, { align: 'right' })
  if (inv.note) {
    y += 9
    doc.setFont('helvetica', 'normal').setFontSize(9).setTextColor(...MUTED)
    doc.text(fit(doc, `Note : ${inv.note}`, W), M, y)
  }

  const pages = doc.getNumberOfPages()
  for (let p = 1; p <= pages; p++) {
    doc.setPage(p)
    doc.setFont('helvetica', 'normal').setFontSize(8).setTextColor(...MUTED)
    doc.text(`${company?.name || 'Mimosa Para'} · facture fournisseur ${inv.number}`, M, 297 - 10)
    doc.text(`Page ${p} / ${pages}`, M + W, 297 - 10, { align: 'right' })
  }
  return doc
}

export const supplierInvoicePdfName = (inv) =>
  `facture-fournisseur_${(inv.supplier_name || '').replace(/[^\w-]+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '')}_${inv.number.replace(/[^\w-]+/g, '-')}.pdf`
