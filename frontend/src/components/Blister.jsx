/**
 * Plaquette « blister » : chaque alvéole représente une part du stock.
 * Les alvéoles pleines contiennent une gélule, les vides restent en creux.
 *
 * segments: [{ count, tone }] — remplis dans l'ordre, le reste est vide.
 */
export default function Blister({ segments = [], cells = 30, columns = 10, size = 'lg', label, animate = true }) {
  const filled = []
  for (const seg of segments) {
    for (let i = 0; i < seg.count && filled.length < cells; i++) filled.push(seg.tone)
  }
  return (
    <div
      className={`blister blister--${size} ${animate ? 'blister--animate' : ''}`}
      style={{ '--cols': columns }}
      role="img"
      aria-label={label}
    >
      {Array.from({ length: cells }, (_, i) => {
        const tone = filled[i]
        return (
          <span
            key={i}
            className={`cell ${tone ? `cell--${tone}` : 'cell--empty'}`}
            style={{ '--i': i }}
          />
        )
      })}
    </div>
  )
}

/** Convertit des comptes en alvéoles proportionnelles (au moins une si > 0). */
export function toSegments(parts, cells) {
  const total = parts.reduce((s, p) => s + p.count, 0) || 1
  let segs = parts.map((p) => ({ ...p, count: p.count > 0 ? Math.max(1, Math.round((p.count / total) * cells)) : 0 }))
  let sum = segs.reduce((s, p) => s + p.count, 0)
  // ajuste l'arrondi sur le plus gros segment
  const biggest = segs.reduce((a, b) => (b.count > a.count ? b : a), segs[0])
  if (biggest) biggest.count += cells - sum
  return segs
}

/** Mini plaquette de 10 alvéoles pour un produit : niveau actuel vs stock maximum. */
export function StockBlister({ quantity, min, max }) {
  const cells = 10
  const ratio = max ? quantity / max : 0
  const count = quantity > 0 ? Math.max(1, Math.min(cells, Math.round(ratio * cells))) : 0
  const tone = quantity === 0 ? 'danger' : quantity <= min ? 'warn' : 'ok'
  return (
    <Blister
      size="sm"
      cells={cells}
      columns={cells}
      animate={false}
      segments={[{ count, tone }]}
      label={`${quantity} unités sur un maximum de ${max}`}
    />
  )
}
