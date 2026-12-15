import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Minus, Plus, ReceiptText, Search, Trash2, UserPlus, X } from 'lucide-react'
import { api } from '../lib/api'
import { n, price, dateTime } from '../lib/format'
import { Badge, Empty, ErrorState, Field, Loader, useFetch, useToast } from '../components/ui'
import { ClientEditor } from './Clients'
import ProductPicker from '../components/ProductPicker'
import { sellable } from '../lib/stock'

export default function Invoices() {
  const [q, setQ] = useState('')
  const navigate = useNavigate()
  const { data, loading, error, reload } = useFetch(() => api.invoices({ q, limit: 200 }), [q])

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Factures</h1>
          <p className="pagehead__sub">Ventes facturées aux clients, prix TTC</p>
        </div>
        <div className="pagehead__actions">
          <Link className="btn btn--primary" to="/factures/nouvelle">
            <Plus size={17} /> Nouvelle facture
          </Link>
        </div>
      </header>

      <div className="toolbar">
        <label className="search search--inline">
          <Search size={16} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="N° de facture ou client…" aria-label="Rechercher une facture" autoComplete="off" />
        </label>
      </div>

      <article className="card card--flush">
        {loading && !data ? (
          <Loader />
        ) : error ? (
          <ErrorState error={error} onRetry={reload} />
        ) : data.length === 0 ? (
          <Empty
            icon={ReceiptText}
            title={q ? 'Aucune facture ne correspond' : 'Aucune facture pour l’instant'}
            action={!q && <Link className="btn btn--primary" to="/factures/nouvelle">Créer la première facture</Link>}
          >
            {q ? 'Essayez un autre numéro ou nom de client.' : 'Chaque facture sort les produits du stock et apparaît ici.'}
          </Empty>
        ) : (
          <div className="tablewrap">
            <table className="table">
              <thead>
                <tr>
                  <th>N°</th>
                  <th>Date</th>
                  <th>Client</th>
                  <th className="right">Articles</th>
                  <th className="right">Total TTC</th>
                  <th>État</th>
                </tr>
              </thead>
              <tbody>
                {data.map((inv) => (
                  <tr key={inv.id} className="row-link" onClick={() => navigate(`/factures/${inv.id}`)}>
                    <td><Link to={`/factures/${inv.id}`} className="invnum num" onClick={(e) => e.stopPropagation()}>{inv.number}</Link></td>
                    <td className="muted">{dateTime(inv.created_at)}</td>
                    <td>
                      {inv.client ? (
                        <span className="cellstack"><span>{inv.client.full_name}</span><small className="muted num">{inv.client.number}</small></span>
                      ) : (
                        <span className="muted">Client comptoir</span>
                      )}
                    </td>
                    <td className="right num">{n(inv.items)}</td>
                    <td className="right num"><strong>{price(inv.total)}</strong></td>
                    <td>{inv.cancelled_at ? <Badge tone="danger">Annulée</Badge> : <Badge tone="ok">Émise</Badge>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>
    </div>
  )
}

// Stock vendable : les lots périmés ne se vendent pas (même règle que le serveur).

export function NewInvoice() {
  const toast = useToast()
  const navigate = useNavigate()
  const { data: products, loading, error, reload } = useFetch(() => api.products(), [])
  const [lines, setLines] = useState([]) // { product, qty, price }
  const [client, setClient] = useState(null)
  const [note, setNote] = useState('')
  const [badLine, setBadLine] = useState(null)
  const [saving, setSaving] = useState(false)

  const total = lines.reduce((s, l) => s + (Number(l.qty) || 0) * (Number(l.price) || 0), 0)

  function add(p) {
    setBadLine(null)
    setLines((ls) => {
      const i = ls.findIndex((l) => l.product.id === p.id)
      if (i >= 0) return ls.map((l, k) => (k === i ? { ...l, qty: Number(l.qty) + 1 } : l))
      return [...ls, { product: p, qty: 1, price: p.sale_price }]
    })
  }

  const update = (i, patch) => {
    setBadLine(null)
    setLines((ls) => ls.map((l, k) => (k === i ? { ...l, ...patch } : l)))
  }
  const remove = (i) => setLines((ls) => ls.filter((_, k) => k !== i))

  async function save() {
    setSaving(true)
    try {
      const inv = await api.createInvoice({
        client: client?.id ?? null,
        note: note.trim(),
        lines: lines.map((l) => ({ product: l.product.id, quantity: Number(l.qty), unit_price: l.price })),
      })
      toast(`Facture ${inv.number} enregistrée`)
      navigate(`/factures/${inv.id}`, { replace: true })
    } catch (err) {
      if (err.fields?.line != null) setBadLine(Number(err.fields.line))
      toast(err.message, 'danger')
      setSaving(false)
    }
  }

  if (loading && !products) return <Loader variant="page" />
  if (error) return <ErrorState error={error} onRetry={reload} />

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Nouvelle facture</h1>
          <p className="pagehead__sub">Les produits sortent du stock à l’enregistrement, lot qui expire le plus tôt en premier</p>
        </div>
        <div className="pagehead__actions">
          <Link className="btn btn--ghost" to="/factures">Annuler</Link>
        </div>
      </header>

      <div className="invoice-editor">
        <article className="card card--flush">
          <ProductPicker products={products} onPick={add} needsStock />

          {lines.length === 0 ? (
            <Empty icon={ReceiptText} title="Aucun produit sur la facture">
              Cherchez un produit ci-dessus, ou scannez son code-barres puis appuyez sur Entrée.
            </Empty>
          ) : (
            <div className="tablewrap">
              <table className="table invlines">
                <thead>
                  <tr>
                    <th>Désignation</th>
                    <th className="right">Qté</th>
                    <th className="right">P.U. TTC</th>
                    <th className="right">Total TTC</th>
                    <th><span className="sr-only">Retirer</span></th>
                  </tr>
                </thead>
                <tbody>
                  {lines.map((l, i) => {
                    const left = sellable(l.product)
                    const over = Number(l.qty) > left
                    return (
                      <tr key={l.product.id} className={badLine === i || over ? 'is-bad' : ''}>
                        <td>
                          <span className="invlines__prod">
                            <strong>{l.product.name}</strong>
                            <small className={over ? 'invlines__warn' : ''}>
                              {l.product.brand} · {over ? `Seulement ${n(left)} en stock` : `${n(left)} en stock`}
                            </small>
                          </span>
                        </td>
                        <td className="right">
                          <span className="stepper">
                            <button type="button" className="iconbtn" onClick={() => update(i, { qty: Math.max(1, Number(l.qty) - 1) })} aria-label={`Une unité de moins : ${l.product.name}`} disabled={Number(l.qty) <= 1}>
                              <Minus size={15} />
                            </button>
                            <input
                              className="cellinput cellinput--qty num"
                              type="number"
                              min="1"
                              inputMode="numeric"
                              value={l.qty}
                              onChange={(e) => update(i, { qty: e.target.value })}
                              aria-label={`Quantité : ${l.product.name}`}
                            />
                            <button type="button" className="iconbtn" onClick={() => update(i, { qty: Number(l.qty) + 1 })} aria-label={`Une unité de plus : ${l.product.name}`}>
                              <Plus size={15} />
                            </button>
                          </span>
                        </td>
                        <td className="right">
                          <input
                            className="cellinput num"
                            type="number"
                            min="0"
                            step="0.001"
                            inputMode="decimal"
                            value={l.price}
                            onChange={(e) => update(i, { price: e.target.value })}
                            aria-label={`Prix unitaire TTC : ${l.product.name}`}
                          />
                        </td>
                        <td className="right num"><strong>{price((Number(l.qty) || 0) * (Number(l.price) || 0))}</strong></td>
                        <td className="right">
                          <button type="button" className="iconbtn" onClick={() => remove(i)} aria-label={`Retirer ${l.product.name}`} title="Retirer">
                            <Trash2 size={16} />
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

        <aside className="card invoice-summary">
          <ClientPicker value={client} onChange={setClient} />
          <Field label="Note" hint="Facultatif, imprimée sur la facture">
            <input value={note} onChange={(e) => setNote(e.target.value)} autoComplete="off" maxLength={200} />
          </Field>
          <dl className="invoice-summary__total">
            <div><dt>Articles</dt><dd className="num">{n(lines.reduce((s, l) => s + (Number(l.qty) || 0), 0))}</dd></div>
            <div className="is-grand"><dt>Total TTC</dt><dd className="num">{price(total)}</dd></div>
          </dl>
          <button className="btn btn--primary invoice-summary__go" onClick={save} disabled={saving || lines.length === 0}>
            {saving ? 'Enregistrement…' : 'Enregistrer la facture'}
          </button>
        </aside>
      </div>
    </div>
  )
}

/** Choix du client : recherche dans les fiches, création sur place, ou client de comptoir (aucun). */
export function ClientPicker({ value, onChange }) {
  const [q, setQ] = useState('')
  const [creating, setCreating] = useState(false)
  const { data: found } = useFetch(() => (q.trim() ? api.clients({ q: q.trim(), limit: 6 }) : Promise.resolve([])), [q])

  if (value) {
    return (
      <div className="field">
        <span className="field__label">Client</span>
        <div className="clientchip">
          <span className="clientchip__text">
            <strong>{value.full_name}</strong>
            <small className="num">{value.number}{value.matricule_fiscal ? ` · MF ${value.matricule_fiscal}` : ''}</small>
          </span>
          <button type="button" className="iconbtn" onClick={() => onChange(null)} aria-label="Retirer le client (client de comptoir)" title="Retirer">
            <X size={16} />
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="clientpick">
      <Field label="Client" hint="Vide : client de comptoir">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Nom ou n° client…" autoComplete="off" spellCheck={false} />
      </Field>
      {found?.length > 0 && (
        <ul className="clientpick__results" aria-label="Clients trouvés">
          {found.map((c) => (
            <li key={c.id}>
              <button type="button" onClick={() => { onChange(c); setQ('') }}>
                <strong>{c.full_name}</strong>
                <small className="num">{c.number}</small>
              </button>
            </li>
          ))}
        </ul>
      )}
      <button type="button" className="textlink clientpick__new" onClick={() => setCreating(true)}>
        <UserPlus size={15} /> Nouveau client
      </button>
      {creating && (
        <ClientEditor
          client={{ first_name: q.trim().split(' ')[0] || '', last_name: q.trim().split(' ').slice(1).join(' ') }}
          onClose={() => setCreating(false)}
          onSaved={(c) => { onChange(c); setCreating(false); setQ('') }}
        />
      )}
    </div>
  )
}
