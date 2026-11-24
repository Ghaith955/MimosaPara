import { useState } from 'react'
import { n, dt } from '../lib/format'

/** Barres groupées : entrées (vert) / sorties (pin) par mois. */
export function FlowBars({ data }) {
  const [hover, setHover] = useState(null)
  const max = Math.max(1, ...data.flatMap((d) => [d.in, d.out]))
  const ticks = niceTicks(max)
  const top = ticks[ticks.length - 1]
  return (
    <div className="flowbars">
      <div className="flowbars__axis" aria-hidden>
        {[...ticks].reverse().map((t) => (
          <span key={t}>{n(t)}</span>
        ))}
      </div>
      <div className="flowbars__plot">
        {ticks.map((t) => (
          <i key={t} className="gridline" style={{ bottom: `${(t / top) * 100}%` }} />
        ))}
        {data.map((d, i) => (
          <div
            key={d.label + d.year}
            className={`flowbars__group ${hover === i ? 'is-hover' : ''}`}
            onMouseEnter={() => setHover(i)}
            onMouseLeave={() => setHover(null)}
          >
            <div className="flowbars__bars">
              <span className="bar bar--in" style={{ height: `${(d.in / top) * 100}%` }} />
              <span className="bar bar--out" style={{ height: `${(d.out / top) * 100}%` }} />
            </div>
            <span className="flowbars__label">{d.label}</span>
            {hover === i && (
              <div className="tip">
                <strong>
                  {d.label} {d.year}
                </strong>
                <span>
                  <b className="dot dot--in" /> Entrées {n(d.in)}
                </span>
                <span>
                  <b className="dot dot--out" /> Sorties {n(d.out)}
                </span>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

/** Courbe lissée du chiffre d'affaires mensuel. */
export function RevenueLine({ data }) {
  const [hover, setHover] = useState(data.length - 1)
  const W = 520
  const H = 180
  const pad = { l: 8, r: 8, t: 24, b: 26 }
  const values = data.map((d) => d.revenue)
  const max = Math.max(1, ...values) * 1.15
  const x = (i) => pad.l + (i * (W - pad.l - pad.r)) / Math.max(1, data.length - 1)
  const y = (v) => pad.t + (1 - v / max) * (H - pad.t - pad.b)
  const pts = data.map((d, i) => [x(i), y(d.revenue)])
  const partial = data[data.length - 1]?.partial
  const solidPts = partial ? pts.slice(0, -1) : pts
  const path = smooth(solidPts)
  const area = `${path} L ${solidPts[solidPts.length - 1][0]} ${H - pad.b} L ${pts[0][0]} ${H - pad.b} Z`
  const tail = partial ? pts.slice(-2) : null
  const h = data[hover]

  return (
    <div className="revline">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-label="Chiffre d'affaires mensuel">
        <defs>
          <linearGradient id="revfill" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="var(--officine)" stopOpacity=".22" />
            <stop offset="1" stopColor="var(--officine)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {[0.25, 0.5, 0.75].map((f) => (
          <line key={f} x1={pad.l} x2={W - pad.r} y1={pad.t + f * (H - pad.t - pad.b)} y2={pad.t + f * (H - pad.t - pad.b)} className="grid" />
        ))}
        <path d={area} fill="url(#revfill)" />
        <path d={path} className="revline__stroke" />
        {tail && (
          <line x1={tail[0][0]} y1={tail[0][1]} x2={tail[1][0]} y2={tail[1][1]} className="revline__stroke revline__stroke--partial" />
        )}
        {h && <line x1={pts[hover][0]} x2={pts[hover][0]} y1={pad.t - 6} y2={H - pad.b} className="revline__cursor" />}
        {pts.map(([px, py], i) => (
          <g key={i}>
            <circle cx={px} cy={py} r={i === hover ? 5.5 : 3} className={`revline__pt ${i === hover ? 'is-on' : ''}`} />
            <rect
              x={px - (W / data.length) / 2}
              y={0}
              width={W / data.length}
              height={H}
              fill="transparent"
              onMouseEnter={() => setHover(i)}
            />
            <text x={px} y={H - 6} textAnchor={i === 0 ? 'start' : i === pts.length - 1 ? 'end' : 'middle'} className="axis">
              {data[i].label}
            </text>
          </g>
        ))}
      </svg>
      {h && (
        <div className="revline__readout" style={{ left: `${(pts[hover][0] / W) * 100}%` }}>
          {dt(h.revenue)}
          {h.partial && <span className="revline__partial"> · mois en cours</span>}
        </div>
      )}
    </div>
  )
}

function smooth(pts) {
  if (pts.length < 2) return ''
  let d = `M ${pts[0][0]} ${pts[0][1]}`
  for (let i = 0; i < pts.length - 1; i++) {
    const [x0, y0] = pts[i - 1] || pts[i]
    const [x1, y1] = pts[i]
    const [x2, y2] = pts[i + 1]
    const [x3, y3] = pts[i + 2] || pts[i + 1]
    const c1x = x1 + (x2 - x0) / 6
    const c1y = y1 + (y2 - y0) / 6
    const c2x = x2 - (x3 - x1) / 6
    const c2y = y2 - (y3 - y1) / 6
    d += ` C ${c1x} ${c1y}, ${c2x} ${c2y}, ${x2} ${y2}`
  }
  return d
}

function niceTicks(max, count = 4) {
  const raw = max / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw)
  return Array.from({ length: count + 1 }, (_, i) => i * step)
}

/** Barre horizontale empilée par catégorie (valeur du stock). */
export function CategoryStack({ categories }) {
  const total = categories.reduce((s, c) => s + c.value, 0) || 1
  return (
    <div className="catstack">
      <div className="catstack__bar">
        {categories.map((c) => (
          <span
            key={c.id}
            style={{ flexGrow: c.value, background: c.color }}
            title={`${c.name} · ${dt(c.value)}`}
          />
        ))}
      </div>
      <ul className="catstack__legend">
        {categories.map((c) => (
          <li key={c.id}>
            <b style={{ background: c.color }} />
            <span className="catstack__name">{c.name}</span>
            <span className="catstack__val">{Math.round((c.value / total) * 100)} %</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
