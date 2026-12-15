// Bon de réception d'une période : PDF A4 en texte vectoriel (sélectionnable), fabriqué dans le navigateur,
// sans Internet. Entrées d'un côté, sorties de l'autre, avec les totaux.
const M = 14 // marge, mm
const W = 210 - 2 * M // largeur utile : 182 mm
const BOTTOM = 297 - 18
const GREEN = [31, 122, 77]
const INK = [27, 42, 36]
const MUTED = [110, 122, 116]
const LINE = [214, 222, 217]
const COLS = [ // [titre, largeur mm, alignement]
  ['Date', 28, 'left'], ['Produit', 56, 'left'], ['Mouvement', 42, 'left'],
  ['Qté', 10, 'right'], ['Prix (DT)', 22, 'right'], ['Montant (DT)', 24, 'right'],
]

// Helvetica de jsPDF ne dessine ni espace fine ni espace insécable : séparateur de milliers = espace simple.
const groupInt = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
const amount = (v) => {
  const [int, dec] = Number(v).toFixed(3).split('.')
  return `${groupInt(int)},${dec}`
}
const pad = (n) => String(n).padStart(2, '0')
const day = (iso) => iso.slice(0, 10).split('-').reverse().join('/')
const stamp = (iso) => {
  const d = new Date(iso)
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function fit(doc, text, width) {
  if (doc.getTextWidth(text) <= width) return text
  let t = text
  while (t.length > 1 && doc.getTextWidth(`${t}...`) > width) t = t.slice(0, -1)
  return `${t.trimEnd()}...`
}

/** Fabrique le document jsPDF à partir de la réponse de GET /api/movements/report/. */
export async function buildPeriodPdf(report) {
  const { jsPDF } = await import('jspdf')
  const doc = new jsPDF({ unit: 'mm', format: 'a4' })
  let y = M

  const text = (s, x, yy, { size = 9.5, bold = false, color = INK, align = 'left' } = {}) => {
    doc.setFont('helvetica', bold ? 'bold' : 'normal').setFontSize(size).setTextColor(...color)
    doc.text(String(s), x, yy, { align })
  }
  const rule = (yy, color = LINE) => doc.setDrawColor(...color).setLineWidth(0.2).line(M, yy, M + W, yy)
  const ensure = (h, redraw) => {
    if (y + h <= BOTTOM) return
    doc.addPage()
    y = M
    redraw?.()
  }

  // En-tête : société à gauche, titre à droite
  const c = report.company || {}
  text(c.name || 'Mimosa Para', M, y + 5, { size: 15, bold: true, color: GREEN })
  const coords = [c.address, c.phone && `Tél. ${c.phone}`, c.matricule_fiscal && `MF ${c.matricule_fiscal}`].filter(Boolean)
  coords.forEach((line, i) => text(line, M, y + 11 + i * 4.5, { size: 9, color: MUTED }))
  text('BON DE RÉCEPTION', M + W, y + 5, { size: 15, bold: true, align: 'right' })
  text('Entrées et sorties de stock', M + W, y + 10.5, { size: 9, color: MUTED, align: 'right' })
  y += Math.max(18, 11 + coords.length * 4.5) + 3
  rule(y)
  y += 7

  // Période
  const same = report.date_from === report.date_to
  text('Période', M, y, { size: 9, color: MUTED })
  text(same ? `Le ${day(report.date_from)}` : `Du ${day(report.date_from)} au ${day(report.date_to)}`, M + 20, y, { size: 11, bold: true })
  text(`Édité le ${stamp(report.generated_at)}`, M + W, y, { size: 9, color: MUTED, align: 'right' })
  y += 9

  const header = () => {
    doc.setFillColor(...GREEN).rect(M, y, W, 7, 'F')
    let x = M
    for (const [title, w, align] of COLS) {
      text(title, align === 'right' ? x + w - 1.5 : x + 1.5, y + 4.8, { size: 8, bold: true, color: [255, 255, 255], align })
      x += w
    }
    y += 7
  }

  const section = (title, rows, totals, tone) => {
    ensure(24)
    text(title, M, y + 4, { size: 12, bold: true, color: tone })
    text(`${totals.lines} ligne${totals.lines > 1 ? 's' : ''} · ${totals.units} unité${totals.units > 1 ? 's' : ''}`, M + W, y + 4, { size: 9, color: MUTED, align: 'right' })
    y += 7
    if (!rows.length) {
      text('Aucun mouvement sur cette période.', M + 1.5, y + 5, { size: 9.5, color: MUTED })
      y += 11
      return
    }
    header()
    rows.forEach((r, i) => {
      ensure(7, header)
      if (i % 2) doc.setFillColor(246, 249, 247).rect(M, y, W, 6.4, 'F')
      // « Marque Produit » ; si c'est trop long pour la colonne, le nom seul (mieux qu'un nom coupé)
      doc.setFont('helvetica', 'normal').setFontSize(8)
      const full = [r.brand, r.product].filter(Boolean).join(' ')
      const label = doc.getTextWidth(full) > COLS[1][1] - 3 && doc.getTextWidth(r.product) <= COLS[1][1] - 3 ? r.product : full
      const cells = [stamp(r.date), label, r.type_label.replace('parapharmacie', 'parapharm.'), String(r.quantity),
        amount(r.unit_price), amount(r.amount)]
      let x = M
      doc.setFont('helvetica', 'normal').setFontSize(8) // fit() mesure avec la police de la ligne
      COLS.forEach(([, w, align], k) => {
        const s = fit(doc, cells[k], w - 3)
        text(s, align === 'right' ? x + w - 1.5 : x + 1.5, y + 4.4, { size: 8, align })
        x += w
      })
      y += 6.4
    })
    ensure(9)
    rule(y, tone)
    text(`Total ${title.toLowerCase()}`, M + 1.5, y + 5.6, { size: 9.5, bold: true })
    text(String(totals.units), M + W - 46 - 1.5, y + 5.6, { size: 9.5, bold: true, align: 'right' })
    text(amount(totals.amount), M + W - 1.5, y + 5.6, { size: 9.5, bold: true, align: 'right' })
    y += 13
  }

  section('Entrées', report.entries, report.totals.entries, GREEN)
  section('Sorties', report.exits, report.totals.exits, [176, 74, 61])

  // Récapitulatif
  ensure(34)
  doc.setFillColor(240, 246, 242).roundedRect(M, y, W, 26, 2, 2, 'F')
  text('Récapitulatif de la période', M + 4, y + 7, { size: 11, bold: true, color: GREEN })
  const { entries: e, exits: s } = report.totals
  const net = e.units - s.units
  text(`Entrées : ${e.units} unité${e.units > 1 ? 's' : ''}  ·  ${amount(e.amount)} DT`, M + 4, y + 14, { size: 9.5 })
  text(`Sorties : ${s.units} unité${s.units > 1 ? 's' : ''}  ·  ${amount(s.amount)} DT`, M + 4, y + 19.5, { size: 9.5 })
  text(`Variation du stock : ${net > 0 ? '+' : net < 0 ? '-' : ''}${Math.abs(net)} unité${Math.abs(net) > 1 ? 's' : ''}`, M + W - 4, y + 14, { size: 10.5, bold: true, align: 'right' })
  text('Montants : quantité × prix unitaire enregistré (achat pour les réceptions, vente TTC pour les ventes).', M + 4, y + 24, { size: 7.5, color: MUTED })
  y += 30
  if (report.truncated) text('Période trop longue : seules les 5 000 premières lignes de chaque côté sont listées. Réduisez la période.', M, y, { size: 8.5, color: [176, 74, 61] })

  // Pied de page numéroté
  const pages = doc.getNumberOfPages()
  for (let p = 1; p <= pages; p += 1) {
    doc.setPage(p)
    rule(297 - 13)
    text(c.name || 'Mimosa Para', M, 297 - 8.5, { size: 8, color: MUTED })
    text(`Page ${p} / ${pages}`, M + W, 297 - 8.5, { size: 8, color: MUTED, align: 'right' })
  }
  return doc
}

export const periodPdfName = (r) => `bon-reception_${r.date_from}${r.date_from === r.date_to ? '' : `_${r.date_to}`}.pdf`
