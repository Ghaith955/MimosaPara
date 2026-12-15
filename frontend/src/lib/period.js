// Périodes rapides du registre : jour, semaine (lundi à dimanche), mois civil. Dates locales AAAA-MM-JJ.
const pad = (n) => String(n).padStart(2, '0')

export const isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

export const PERIOD_PRESETS = [
  { key: 'day', label: 'Aujourd’hui' },
  { key: 'week', label: 'Cette semaine' },
  { key: 'month', label: 'Ce mois-ci' },
]

export function presetRange(key, now = new Date()) {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  if (key === 'week') {
    const monday = new Date(today)
    monday.setDate(today.getDate() - ((today.getDay() + 6) % 7))
    const sunday = new Date(monday)
    sunday.setDate(monday.getDate() + 6)
    return { date_from: isoDay(monday), date_to: isoDay(sunday) }
  }
  if (key === 'month') {
    return {
      date_from: isoDay(new Date(today.getFullYear(), today.getMonth(), 1)),
      date_to: isoDay(new Date(today.getFullYear(), today.getMonth() + 1, 0)),
    }
  }
  return { date_from: isoDay(today), date_to: isoDay(today) }
}

/** Raccourci actif d'après les dates choisies (pour le surligner), ou '' si ce sont des dates libres. */
export function activePreset(from, to) {
  return PERIOD_PRESETS.find((p) => {
    const r = presetRange(p.key)
    return r.date_from === from && r.date_to === to
  })?.key || ''
}
