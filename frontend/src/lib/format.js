const int = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const dec = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: 3, maximumFractionDigits: 3 })

// Le français sépare les milliers par une espace fine insécable (U+202F) que la capture PDF
// (html2canvas) n'affiche pas : on utilise l'espace insécable classique, visible partout.
const nbsp = (s) => s.replace(/\u202f/g, '\u00a0')

export const n = (v) => nbsp(int.format(Number(v) || 0))
export const dt = (v) => `${n(v)}\u00a0DT`
export const price = (v) => `${nbsp(dec.format(Number(v) || 0))}\u00a0DT`
export const pct = (v, digits = 1) =>
  `${nbsp((Number(v) || 0).toLocaleString('fr-FR', { minimumFractionDigits: digits, maximumFractionDigits: digits }))}\u00a0%`

export const date = (d) =>
  d ? new Date(d).toLocaleDateString('fr-FR', { day: '2-digit', month: 'short', year: 'numeric' }) : '—'

export const dateTime = (d) =>
  d
    ? new Date(d).toLocaleString('fr-FR', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
    : '—'

export const STATUS = {
  ok: { label: 'En stock', tone: 'ok' },
  low: { label: 'Stock bas', tone: 'warn' },
  out: { label: 'Rupture', tone: 'danger' },
}

export function expiryTone(days) {
  if (days < 0) return 'danger'
  if (days <= 30) return 'danger'
  if (days <= 90) return 'warn'
  return 'ok'
}

// Montant en toutes lettres, comme sur une facture tunisienne :
// 122.5 → « Cent vingt-deux dinars et 500 millimes »
const UNITS = ['zéro', 'un', 'deux', 'trois', 'quatre', 'cinq', 'six', 'sept', 'huit', 'neuf', 'dix',
  'onze', 'douze', 'treize', 'quatorze', 'quinze', 'seize']
const TENS = ['', '', 'vingt', 'trente', 'quarante', 'cinquante', 'soixante', 'soixante', 'quatre-vingt', 'quatre-vingt']

function below100(n) {
  if (n < 17) return UNITS[n]
  if (n < 20) return `dix-${UNITS[n - 10]}`
  const t = Math.floor(n / 10)
  const u = n % 10
  if (t === 7 || t === 9) return t === 7 && u === 1 ? 'soixante et onze' : `${TENS[t]}-${below100(10 + u)}`
  if (u === 0) return t === 8 ? 'quatre-vingts' : TENS[t]
  if (u === 1 && t !== 8) return `${TENS[t]} et un`
  return `${TENS[t]}-${UNITS[u]}`
}

function below1000(n) {
  const h = Math.floor(n / 100)
  const r = n % 100
  const hundreds = h === 0 ? '' : h === 1 ? 'cent' : `${UNITS[h]} cent${r === 0 ? 's' : ''}`
  return [hundreds, r ? below100(r) : ''].filter(Boolean).join(' ')
}

function words(n) {
  if (n === 0) return 'zéro'
  const m = Math.floor(n / 1e6)
  const k = Math.floor(n / 1000) % 1000
  const r = n % 1000
  return [
    m ? `${below1000(m)} million${m > 1 ? 's' : ''}` : '',
    k ? (k === 1 ? 'mille' : `${below1000(k).replace(/cents$/, 'cent')} mille`) : '',
    r ? below1000(r) : '',
  ].filter(Boolean).join(' ')
}

export function amountInWords(v) {
  const millimes = Math.round((Number(v) || 0) * 1000)
  const d = Math.floor(millimes / 1000)
  const mm = millimes % 1000
  const text = `${words(d)} dinar${d > 1 ? 's' : ''}${mm ? ` et ${mm} millimes` : ''}`
  return text[0].toUpperCase() + text.slice(1)
}
