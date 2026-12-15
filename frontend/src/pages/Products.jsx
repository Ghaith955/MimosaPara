import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Plus, Search, PackageSearch, Pencil, ArrowLeftRight, ImagePlus, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { n, price, date, STATUS, expiryTone } from '../lib/format'
import { StockBlister } from '../components/Blister'
import { Badge, Brand, Empty, ErrorState, Field, Loader, Modal, useFetch, useToast, useFocusFirstError } from '../components/ui'
import { useUser } from '../lib/user'

const FILTERS = [
  { key: '', label: 'Tous' },
  { key: 'ok', label: 'En stock' },
  { key: 'low', label: 'Stock bas' },
  { key: 'out', label: 'Rupture' },
]

export default function Products({ onNewMovement, refreshKey }) {
  const { isAdmin } = useUser()
  const [params, setParams] = useSearchParams()
  const q = params.get('q') || ''
  const status = params.get('status') || ''
  const category = params.get('category') || ''
  const openId = params.get('open')
  const [search, setSearch] = useState(q)
  const [editing, setEditing] = useState(null)

  useEffect(() => setSearch(q), [q])
  useEffect(() => {
    const t = setTimeout(() => search !== q && update({ q: search }), 250)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search])

  const { data: products, loading, error, reload } = useFetch(
    () => api.products({ q, status, category }),
    [q, status, category, refreshKey],
  )
  const { data: categories, reload: reloadCategories } = useFetch(api.categories)
  const { data: suppliers } = useFetch(api.suppliers)

  useEffect(() => {
    if (openId && products) {
      const p = products.find((x) => String(x.id) === openId)
      if (p) setEditing(p)
    }
  }, [openId, products])

  function update(next) {
    const p = new URLSearchParams(params)
    Object.entries(next).forEach(([k, v]) => (v ? p.set(k, v) : p.delete(k)))
    setParams(p, { replace: true })
  }

  const active = useMemo(() => (products || []).filter((p) => p.is_active), [products])

  const closeEditor = () => {
    setEditing(null)
    if (openId) update({ open: '' })
  }

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Produits</h1>
          <p className="pagehead__sub">{products ? `${n(active.length)} références au catalogue` : 'Catalogue'}</p>
        </div>
        <div className="pagehead__actions">
          <button className="btn btn--primary" onClick={() => setEditing({})}>
            <Plus size={17} /> Ajouter un produit
          </button>
        </div>
      </header>

      <div className="toolbar">
        <label className="search search--inline">
          <Search size={16} />
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Nom, marque ou code-barres" aria-label="Filtrer les produits" />
        </label>
        <div className="segmented" role="tablist" aria-label="Filtrer par état du stock">
          {FILTERS.map((f) => (
            <button key={f.key} role="tab" aria-selected={status === f.key} className={status === f.key ? 'is-on' : ''} onClick={() => update({ status: f.key })}>
              {f.label}
            </button>
          ))}
        </div>
        <select className="select" value={category} onChange={(e) => update({ category: e.target.value })} aria-label="Catégorie">
          <option value="">Toutes les catégories</option>
          {categories?.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </div>

      <article className="card card--flush">
        {loading && !products ? (
          <Loader />
        ) : error ? (
          <ErrorState error={error} onRetry={reload} />
        ) : active.length === 0 ? (
          <Empty icon={PackageSearch} title="Aucun produit ne correspond" action={<button className="btn" onClick={() => setParams({})}>Effacer les filtres</button>}>
            Essayez un autre mot-clé ou retirez un filtre.
          </Empty>
        ) : (
          <div className="tablewrap">
            <table className="table table--products">
              <thead>
                <tr>
                  <th>Produit</th>
                  <th className="col-cat">Catégorie</th>
                  <th className="col-level">Niveau de stock</th>
                  <th className="right">Qté</th>
                  <th className="col-exp">Prochaine péremption</th>
                  <th className="right">Prix de vente</th>
                  <th>État</th>
                  <th><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {active.map((p) => {
                  const days = p.next_expiry ? Math.round((new Date(p.next_expiry) - new Date()) / 864e5) : null
                  return (
                    <tr key={p.id}>
                      <td>
                        <button className="prodcell" onClick={() => setEditing(p)}>
                          <Brand brand={p.brand} color={p.category_color} image={p.image} />
                          <span>
                            <strong>{p.name}</strong>
                            <small>{p.brand} · {p.barcode}</small>
                          </span>
                        </button>
                      </td>
                      <td className="col-cat">
                        <span className="cat"><b style={{ background: p.category_color }} />{p.category_name}</span>
                      </td>
                      <td className="col-level"><StockBlister quantity={p.quantity} min={p.min_stock} max={p.max_stock} /></td>
                      <td className="right num"><strong>{n(p.quantity)}</strong><small className="muted"> / {p.max_stock}</small></td>
                      <td className="col-exp">
                        {days == null ? <span className="muted">—</span> : (
                          <span className={`expiry expiry--${expiryTone(days)}`}>{date(p.next_expiry)}</span>
                        )}
                      </td>
                      <td className="right num">{price(p.sale_price)}</td>
                      <td><Badge tone={STATUS[p.status].tone}>{STATUS[p.status].label}</Badge></td>
                      <td className="right nowrap">
                        {isAdmin && (
                          <button className="iconbtn" onClick={() => onNewMovement({ product: p.id })} aria-label={`Ajuster le stock de ${p.name}`} title="Ajuster le stock">
                            <ArrowLeftRight size={16} />
                          </button>
                        )}
                        <button className="iconbtn" onClick={() => setEditing(p)} aria-label={`Modifier ${p.name}`} title="Modifier">
                          <Pencil size={16} />
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </article>

      {editing && (
        <ProductEditor
          product={editing}
          categories={categories || []}
          onCategoryAdded={reloadCategories}
          suppliers={suppliers || []}
          onClose={closeEditor}
          onSaved={() => {
            closeEditor()
            reload()
          }}
        />
      )}
    </div>
  )
}

const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const PHOTO_MAX = 5 * 1024 * 1024

function PhotoPicker({ current, error, onPick, onRemove }) {
  const input = useRef(null)
  const [over, setOver] = useState(false)
  const drop = (e) => {
    e.preventDefault()
    setOver(false)
    onPick(e.dataTransfer.files?.[0])
  }
  return (
    <div className="photo">
      <button
        type="button"
        className={`photo__drop ${over ? 'is-over' : ''} ${current ? 'has-img' : ''}`}
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => setOver(false)}
        onDrop={drop}
        aria-label={current ? 'Changer la photo du produit' : 'Ajouter une photo du produit'}
      >
        {current ? (
          <img src={current} alt="" />
        ) : (
          <span className="photo__empty">
            <ImagePlus size={26} strokeWidth={1.6} />
            <strong>Ajouter une photo</strong>
            <small>Glissez une image ou cliquez</small>
          </span>
        )}
      </button>
      <input
        ref={input}
        type="file"
        accept={PHOTO_TYPES.join(',')}
        hidden
        onChange={(e) => {
          onPick(e.target.files?.[0])
          e.target.value = ''
        }}
      />
      {current && (
        <div className="photo__actions">
          <button type="button" className="textlink" onClick={() => input.current?.click()}>Changer</button>
          <button type="button" className="textlink textlink--danger" onClick={onRemove}>
            <Trash2 size={13} /> Retirer
          </button>
        </div>
      )}
      {error ? <span className="field__error">{error}</span> : !current && <span className="field__hint">JPG, PNG ou WebP · 5 Mo max</span>}
    </div>
  )
}

const EMPTY = { name: '', brand: '', description: '', barcode: '', category: '', supplier: '', purchase_price: '', sale_price: '', tva_rate: '19.00', min_stock: 5, max_stock: 40, location: '' }
const TVA_SUGGESTIONS = ['0', '7', '13', '19'] // taux courants proposés ; tout autre taux est accepté

function ProductEditor({ product, categories: initialCategories, suppliers, onClose, onSaved, onCategoryAdded }) {
  const toast = useToast()
  const { isAdmin } = useUser()
  const isNew = !product.id
  const [form, setForm] = useState(() => ({ ...EMPTY, ...product, supplier: product.supplier ?? '' }))
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const [photo, setPhoto] = useState({}) // { file, preview, removed, error }
  const [confirming, setConfirming] = useState(false)
  const [categories, setCategories] = useState(initialCategories)
  const [newCategory, setNewCategory] = useState(null) // null = fermé ; sinon { name, error, saving }
  useEffect(() => setCategories(initialCategories), [initialCategories])
  useFocusFirstError(errors, 'product-form')
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))

  useEffect(() => () => photo.preview && URL.revokeObjectURL(photo.preview), [photo.preview])

  async function addCategory() {
    if (!newCategory?.name.trim()) return setNewCategory((c) => ({ ...c, error: 'Donnez un nom à la catégorie.' }))
    setNewCategory((c) => ({ ...c, saving: true, error: null }))
    try {
      const created = await api.saveCategory({ name: newCategory.name })
      setCategories((list) => [...list, created].sort((a, b) => a.name.localeCompare(b.name, 'fr')))
      setForm((f) => ({ ...f, category: String(created.id) }))
      setNewCategory(null)
      toast(`Catégorie « ${created.name} » ajoutée`)
      onCategoryAdded?.()
    } catch (er) {
      setNewCategory((c) => ({ ...c, saving: false, error: er.fields?.name?.[0] || er.message }))
    }
  }

  function pickPhoto(file) {
    if (!file) return
    if (!PHOTO_TYPES.includes(file.type)) return setPhoto((p) => ({ ...p, error: 'Format accepté : JPG, PNG ou WebP.' }))
    if (file.size > PHOTO_MAX) return setPhoto((p) => ({ ...p, error: 'Image trop lourde : 5 Mo maximum.' }))
    setPhoto({ file, preview: URL.createObjectURL(file) })
  }

  // Marge de vente : un champ libre, propre à ce produit (rien n'est mémorisé ni réglé ailleurs).
  // prix de vente = prix d'achat × (1 + marge ÷ 100). Marge, prix d'achat et prix de vente restent liés :
  //   - on tape la marge  → le prix de vente se calcule ;
  //   - on tape le prix de vente → la marge se déduit ;
  //   - on change le prix d'achat → le prix de vente suit la marge tapée (sinon il ne bouge pas).
  const [marge, setMarge] = useState(() => {
    const buy = Number(product.purchase_price)
    return buy > 0 && Number(product.sale_price) > 0 ? String(+(((product.sale_price / buy) - 1) * 100).toFixed(2)) : ''
  })
  const [margeTyped, setMargeTyped] = useState(false) // vrai dès que l'utilisateur tape lui-même la marge
  const MARGE_ERROR = 'La marge de vente doit être un nombre entre 0 et 200 %.'
  const margeValue = (v) => {
    const s = String(v).trim().replace(',', '.')
    const m = Number(s)
    return s !== '' && Number.isFinite(m) && m >= 0 && m <= 200 ? m : null
  }
  const priceFrom = (buy, m) => (Number(buy) > 0 && m != null ? (Number(buy) * (1 + m / 100)).toFixed(3) : null)
  const onMarge = (e) => {
    const v = e.target.value
    setMarge(v)
    setMargeTyped(true)
    const price = priceFrom(form.purchase_price, margeValue(v))
    if (price) setForm((f) => ({ ...f, sale_price: price }))
  }
  const onPurchase = (e) => {
    const v = e.target.value
    const price = margeTyped ? priceFrom(v, margeValue(marge)) : null
    setForm((f) => ({ ...f, purchase_price: v, ...(price ? { sale_price: price } : {}) }))
  }
  const onSale = (e) => {
    const v = e.target.value
    setForm((f) => ({ ...f, sale_price: v }))
    setMargeTyped(false)
    setMarge(Number(form.purchase_price) > 0 && Number(v) > 0 ? String(+(((v / form.purchase_price) - 1) * 100).toFixed(2)) : '')
  }

  async function save(e) {
    e.preventDefault()
    setErrors({})
    if (margeTyped && marge.trim() !== '' && margeValue(marge) == null) {
      setErrors({ marge_vente: [MARGE_ERROR] })
      return
    }
    setSaving(true)
    try {
      const body = { ...form, supplier: form.supplier || null }
      if (margeTyped && margeValue(marge) != null) body.marge_vente = String(margeValue(marge))
      delete body.lots
      delete body.image
      const saved = await api.saveProduct(body)
      if (photo.file) await api.uploadProductImage(saved.id, photo.file)
      else if (photo.removed && product.image) await api.removeProductImage(saved.id)
      toast(isNew ? 'Produit ajouté' : 'Produit enregistré')
      onSaved()
    } catch (err) {
      setErrors(err.fields || {})
      toast(err.message, 'danger')
    } finally {
      setSaving(false)
    }
  }

  async function archive() {
    setSaving(true)
    try {
      await api.deleteProduct(product.id)
      toast('Produit retiré du catalogue')
      onSaved()
    } catch (err) {
      toast(err.message, 'danger')
      setSaving(false)
    }
  }

  const err = (k) => errors[k]?.[0]

  return (
    <Modal
      wide
      title={isNew ? 'Nouveau produit' : product.name}
      onClose={onClose}
      footer={confirming ? (
        <div className="confirm" role="alertdialog" aria-label="Confirmer le retrait">
          <p>Retirer « {product.name} » du catalogue ? L’historique des mouvements est conservé.</p>
          <button type="button" className="btn btn--ghost" onClick={() => setConfirming(false)} autoFocus>Annuler</button>
          <button type="button" className="btn btn--danger" onClick={archive} disabled={saving}>
            {saving ? 'Retrait…' : 'Oui, retirer'}
          </button>
        </div>
      ) : (
        <>
          {!isNew && isAdmin && <button type="button" className="btn btn--danger-ghost" onClick={() => setConfirming(true)}>Retirer du catalogue</button>}
          <span className="spacer" />
          <button type="button" className="btn btn--ghost" onClick={onClose}>Annuler</button>
          <button className="btn btn--primary" form="product-form" disabled={saving}>
            {saving ? 'Enregistrement…' : isNew ? 'Ajouter le produit' : 'Enregistrer'}
          </button>
        </>
      )}
    >
      <form id="product-form" className="form" onSubmit={save} autoComplete="off">
        <div className="prodhead field--span2">
          <PhotoPicker
            current={photo.removed ? null : photo.preview || product.image}
            error={photo.error}
            onPick={pickPhoto}
            onRemove={() => setPhoto({ removed: true })}
          />
          <div className="prodhead__fields">
            <Field label="Nom du produit" error={err('name')}>
              <input required value={form.name} onChange={set('name')} placeholder="Ex. Crème hydratante 50 ml…" />
            </Field>
            <Field label="Marque" error={err('brand')}>
              <input value={form.brand} onChange={set('brand')} />
            </Field>
            <Field label="Code-barres (EAN)" error={err('barcode')}>
              <input required value={form.barcode} onChange={set('barcode')} inputMode="numeric" spellCheck={false} />
            </Field>
          </div>
        </div>
        <Field label="Catégorie" error={err('category')}>
          <select required value={form.category} onChange={set('category')}>
            <option value="" disabled>Choisir…</option>
            {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          {newCategory ? (
            <span className="newcat">
              <input
                autoFocus
                value={newCategory.name}
                placeholder="Nom de la nouvelle catégorie"
                aria-label="Nom de la nouvelle catégorie"
                maxLength={80}
                onChange={(e) => setNewCategory({ name: e.target.value })}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') { e.preventDefault(); addCategory() }
                  if (e.key === 'Escape') { e.stopPropagation(); setNewCategory(null) }
                }}
              />
              <button type="button" className="btn btn--primary btn--small" onClick={addCategory} disabled={newCategory.saving}>
                {newCategory.saving ? 'Ajout…' : 'Ajouter'}
              </button>
              <button type="button" className="btn btn--ghost btn--small" onClick={() => setNewCategory(null)}>Annuler</button>
              {newCategory.error && <span className="field__error newcat__error">{newCategory.error}</span>}
            </span>
          ) : (
            <button type="button" className="textlink newcat__open" onClick={() => setNewCategory({ name: '' })}>
              <Plus size={15} /> Nouvelle catégorie
            </button>
          )}
        </Field>
        <Field label="Fournisseur" error={err('supplier')}>
          <select value={form.supplier} onChange={set('supplier')}>
            <option value="">Aucun</option>
            {suppliers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </Field>
        <Field label="Prix d'achat (DT)" error={err('purchase_price')}>
          <input type="number" step="0.001" min="0" value={form.purchase_price} onChange={onPurchase} />
        </Field>
        <Field label="Marge de vente (%)" error={err('marge_vente')} hint="Prix de vente = prix d’achat × (1 + marge ÷ 100). À régler pour chaque produit">
          <input type="number" step="any" inputMode="decimal" value={marge} onChange={onMarge} placeholder="Ex. 30" />
        </Field>
        <Field label="Prix de vente (DT)" error={err('sale_price')}>
          <input type="number" step="0.001" min="0" value={form.sale_price} onChange={onSale} />
        </Field>
        <Field label="TVA (%)" error={err('tva_rate')} hint="N’importe quel taux (ex. 19 ou 5,5). Le prix de vente est TTC">
          <input type="number" step="0.01" min="0" max="100" list="tva-courantes" value={form.tva_rate} onChange={set('tva_rate')} />
          <datalist id="tva-courantes">
            {TVA_SUGGESTIONS.map((r) => <option key={r} value={r}>{r} %</option>)}
          </datalist>
        </Field>
        <Field label="Seuil d'alerte" error={err('min_stock')} hint="Stock bas en dessous de ce nombre">
          <input type="number" min="0" value={form.min_stock} onChange={set('min_stock')} />
        </Field>
        <Field label="Stock maximum" error={err('max_stock')} hint="Sert au calcul des commandes">
          <input type="number" min="0" value={form.max_stock} onChange={set('max_stock')} />
        </Field>
        <Field label="Emplacement" error={err('location')} hint="Rayon ou étagère">
          <input value={form.location} onChange={set('location')} placeholder="Ex. A3…" />
        </Field>
        <Field label="Description" error={err('description')} span={2}>
          <textarea value={form.description} onChange={set('description')} rows={3} maxLength={2000} />
        </Field>
      </form>

      {!isNew && (
        <section className="lots">
          <h3>Lots en stock</h3>
          {product.lots?.filter((l) => l.quantity > 0).length ? (
            <ul>
              {product.lots.filter((l) => l.quantity > 0).map((l) => (
                <li key={l.id}>
                  <span className="num">Lot {l.lot_number}</span>
                  <span className={`expiry expiry--${expiryTone(l.days_left)}`}>
                    Expire le {date(l.expiry_date)}
                  </span>
                  <strong className="num">{n(l.quantity)} u.</strong>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">Aucun lot en stock. Enregistrez une entrée pour réapprovisionner.</p>
          )}
        </section>
      )}
      {!isNew && <PriceHistory productId={product.id} />}
    </Modal>
  )
}

const fmt = (field, v) => (field === 'tva_rate' ? `${Number(v).toLocaleString('fr-FR')} %` : price(v))

function PriceHistory({ productId }) {
  const { data } = useFetch(() => api.priceHistory(productId), [productId])
  if (!data?.length) return null
  return (
    <section className="lots pricehistory">
      <h3>Historique des prix</h3>
      <ul>
        {data.map((h) => (
          <li key={h.id}>
            <span>{h.field_label}</span>
            <span className="num">{fmt(h.field, h.old_price)} → <strong>{fmt(h.field, h.new_price)}</strong></span>
            <span className="muted small">{h.user_name} · {date(h.changed_at)}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
