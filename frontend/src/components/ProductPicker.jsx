import { useMemo, useState } from 'react'
import { Search } from 'lucide-react'
import { n, price } from '../lib/format'
import { sellable } from '../lib/stock'
import { Brand } from './ui'

/**
 * Recherche d'un produit par nom, marque ou code-barres. Entrée ajoute le code-barres exact
 * (douchette) ou l'unique résultat. `needsStock` : un produit sans stock vendable est grisé.
 */
export default function ProductPicker({ products, onPick, needsStock = false, showPrice = 'sale_price', autoFocus = true }) {
  const [search, setSearch] = useState('')
  const active = useMemo(() => (products || []).filter((p) => p.is_active), [products])
  const matches = useMemo(() => {
    const s = search.trim().toLowerCase()
    if (!s) return []
    return active.filter((p) => `${p.name} ${p.brand} ${p.barcode}`.toLowerCase().includes(s)).slice(0, 6)
  }, [active, search])

  function pick(p) {
    onPick(p)
    setSearch('')
  }

  function onKey(e) {
    if (e.key !== 'Enter') return
    e.preventDefault()
    const exact = active.find((p) => p.barcode === search.trim())
    const target = exact || (matches.length === 1 ? matches[0] : null)
    if (target && (!needsStock || sellable(target) > 0)) pick(target)
  }

  return (
    <div className="picker">
      <label className="search">
        <Search size={16} />
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          onKeyDown={onKey}
          placeholder="Ajouter un produit : nom, marque ou code-barres…"
          aria-label="Ajouter un produit"
          autoComplete="off"
          spellCheck={false}
          autoFocus={autoFocus}
        />
      </label>
      {matches.length > 0 && (
        <ul className="picker__results" role="listbox" aria-label="Produits trouvés">
          {matches.map((p) => {
            const left = sellable(p)
            return (
              <li key={p.id}>
                <button type="button" onClick={() => pick(p)} disabled={needsStock && left === 0}>
                  <Brand brand={p.brand} color={p.category_color} image={p.image} />
                  <span className="picker__name">
                    <strong>{p.name}</strong>
                    <small>{p.brand} · {p.barcode}</small>
                  </span>
                  <span className="picker__stock num">{left === 0 ? 'Rupture' : `${n(left)} en stock`}</span>
                  {showPrice && <strong className="num">{price(p[showPrice])}</strong>}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
