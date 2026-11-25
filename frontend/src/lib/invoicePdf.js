// PDF A4 de la facture, fabriqué dans le navigateur (aucune connexion Internet, aucune boîte d'impression).
const MARGIN = 14 // mm
const WIDTH = 210 - 2 * MARGIN // 182 mm : la feuille est capturée à cette largeur exacte (classe is-capturing)
const PAGE = 297 - 2 * MARGIN // hauteur utile d'une page

/**
 * Capture la feuille puis la découpe en pages A4. Une page ne se termine qu'entre deux lignes
 * du tableau ou entre deux blocs : aucune ligne coupée en deux, rien de répété dans les marges.
 * Renvoie le document jsPDF (l'appelant choisit `save` ou `output`).
 */
export async function buildInvoicePdf(sheet) {
  const [{ default: html2canvas }, { jsPDF }] = await Promise.all([import('html2canvas'), import('jspdf')])
  sheet.classList.add('is-capturing')
  try {
    const top = sheet.getBoundingClientRect().top
    const breaks = [...sheet.querySelectorAll('.invoice__lines tr, .invoice__body > *')].map(
      (el) => el.getBoundingClientRect().bottom - top,
    )
    const total = sheet.offsetHeight
    const pxPerMm = sheet.offsetWidth / WIDTH
    const canvas = await html2canvas(sheet, { scale: 2, backgroundColor: '#ffffff', useCORS: true })
    const scale = canvas.width / sheet.offsetWidth
    const pdf = new jsPDF({ unit: 'mm', format: 'a4' })

    for (let start = 0, page = 0; start < total - 1; page += 1) {
      let end = Math.min(start + PAGE * pxPerMm, total)
      if (end < total) {
        const fits = breaks.filter((b) => b > start + 1 && b <= end)
        if (fits.length) end = Math.max(...fits)
      }
      const sy = Math.round(start * scale)
      const sh = Math.min(Math.round(end * scale), canvas.height) - sy
      const slice = document.createElement('canvas')
      slice.width = canvas.width
      slice.height = sh
      const ctx = slice.getContext('2d')
      ctx.fillStyle = '#ffffff'
      ctx.fillRect(0, 0, slice.width, sh)
      ctx.drawImage(canvas, 0, sy, canvas.width, sh, 0, 0, canvas.width, sh)
      if (page > 0) pdf.addPage()
      // JPEG : quelques centaines de Ko au lieu de plusieurs Mo
      pdf.addImage(slice.toDataURL('image/jpeg', 0.92), 'JPEG', MARGIN, MARGIN, WIDTH, (end - start) / pxPerMm)
      start = end
    }
    return pdf
  } finally {
    sheet.classList.remove('is-capturing')
  }
}
