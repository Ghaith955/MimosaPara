const BASE = '/api'
export const OFFLINE_MESSAGE =
  'Mimosa Para ne répond plus (le programme a été arrêté). Double-cliquez sur « Mimosa Para » sur le Bureau, ' +
  'puis cliquez à nouveau ici : ce que vous avez saisi est conservé.'

function csrfToken() {
  return document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] || ''
}

async function request(path, options = {}) {
  const method = options.method || 'GET'
  const isForm = options.body instanceof FormData
  let res
  try {
    res = await fetch(`${BASE}${path}`, {
      ...options,
      credentials: 'same-origin',
      headers: {
        ...(isForm ? {} : { 'Content-Type': 'application/json' }),
        ...(method !== 'GET' ? { 'X-CSRFToken': decodeURIComponent(csrfToken()) } : {}),
      },
      body: isForm ? options.body : options.body ? JSON.stringify(options.body) : undefined,
    })
  } catch {
    // Pas de réponse du tout (« Failed to fetch ») : le programme Mimosa Para est arrêté sur ce PC.
    const err = new Error(OFFLINE_MESSAGE)
    err.offline = true
    throw err
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null)
  // Session expirée : l'application revient à l'écran de connexion.
  if ((res.status === 401 || res.status === 403) && !path.startsWith('/auth/')) {
    window.dispatchEvent(new Event('auth:expired'))
  }
  if (!res.ok) {
    const err = new Error(firstError(data) || `Erreur ${res.status}`)
    err.fields = data
    throw err
  }
  return data
}

// Premier message lisible, même dans les erreurs imbriquées des lignes ({ lines: [{}, { quantity: ['…'] }] }).
function firstError(data) {
  if (typeof data === 'string') return data
  if (!data || typeof data !== 'object') return null
  for (const v of Object.values(data)) {
    const found = firstError(v)
    if (found) return found
  }
  return null
}

const qs = (params = {}) => {
  const p = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== '' && v != null))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const api = {
  me: () => request('/auth/me/'),
  login: (username, password) => request('/auth/login/', { method: 'POST', body: { username, password } }),
  logout: () => request('/auth/logout/', { method: 'POST' }),
  changePassword: (body) => request('/auth/password/', { method: 'POST', body }),
  dashboard: () => request('/dashboard/'),
  products: (params) => request(`/products/${qs(params)}`),
  product: (id) => request(`/products/${id}/`),
  saveProduct: (p) =>
    p.id ? request(`/products/${p.id}/`, { method: 'PATCH', body: p }) : request('/products/', { method: 'POST', body: p }),
  uploadProductImage: (id, file) => {
    const fd = new FormData()
    fd.append('image', file)
    return request(`/products/${id}/image/`, { method: 'POST', body: fd })
  },
  removeProductImage: (id) => request(`/products/${id}/image/`, { method: 'DELETE' }),
  deleteProduct: (id) => request(`/products/${id}/`, { method: 'DELETE' }),
  categories: () => request('/categories/'),
  saveCategory: (c) =>
    c.id ? request(`/categories/${c.id}/`, { method: 'PATCH', body: c }) : request('/categories/', { method: 'POST', body: c }),
  suppliers: () => request('/suppliers/'),
  saveSupplier: (s) =>
    s.id ? request(`/suppliers/${s.id}/`, { method: 'PATCH', body: s }) : request('/suppliers/', { method: 'POST', body: s }),
  lots: (params) => request(`/lots/${qs(params)}`),
  movements: (params) => request(`/movements/${qs(params)}`),
  createMovement: (m) => request('/movements/', { method: 'POST', body: m }),
  invoices: (params) => request(`/invoices/${qs(params)}`),
  invoice: (id) => request(`/invoices/${id}/`),
  createInvoice: (inv) => request('/invoices/', { method: 'POST', body: inv }),
  cancelInvoice: (id) => request(`/invoices/${id}/cancel/`, { method: 'POST' }),
  updateInvoice: (id, body) => request(`/invoices/${id}/`, { method: 'PATCH', body }),
  revenue: (params) => request(`/revenue/${qs(params)}`),
  revenueExportUrl: (params) => `${BASE}/revenue/export/${qs(params)}`,
  clients: (params) => request(`/clients/${qs(params)}`),
  client: (id) => request(`/clients/${id}/`),
  saveClient: (c) =>
    c.id ? request(`/clients/${c.id}/`, { method: 'PATCH', body: c }) : request('/clients/', { method: 'POST', body: c }),
  companySettings: () => request('/settings/'),
  saveCompanySettings: (s) => request('/settings/', { method: 'PATCH', body: s }),
  movementReport: (params) => request(`/movements/report/${qs(params)}`),
  users: () => request('/users/'),
  saveUser: (u) =>
    u.id ? request(`/users/${u.id}/`, { method: 'PATCH', body: u }) : request('/users/', { method: 'POST', body: u }),
  priceHistory: (productId) => request(`/products/${productId}/price-history/`),
  movementFacets: () => request('/movements/facets/'),
  movementsExportUrl: (params) => `${BASE}/movements/export/${qs(params)}`,
  receipts: (params) => request(`/receipts/${qs(params)}`),
  receipt: (id) => request(`/receipts/${id}/`),
  receiptDefaults: () => request('/receipts/defaults/'),
  supplierProducts: (params) => request(`/receipts/supplier-products/${qs(params)}`),
  saveReceipt: (r) =>
    r.id ? request(`/receipts/${r.id}/`, { method: 'PATCH', body: r }) : request('/receipts/', { method: 'POST', body: r }),
  validateReceipt: (id) => request(`/receipts/${id}/validate/`, { method: 'POST' }),
  deleteReceipt: (id) => request(`/receipts/${id}/`, { method: 'DELETE' }),
  supplierInvoices: (params) => request(`/supplier-invoices/${qs(params)}`),
  supplierInvoice: (id) => request(`/supplier-invoices/${id}/`),
  supplierInvoiceMonths: (supplier, year) => request(`/supplier-invoices/months/${qs({ supplier, year })}`),
  supplierInvoiceCandidates: (params) => request(`/supplier-invoices/candidates/${qs(params)}`),
  supplierInvoiceProducts: (params) => request(`/supplier-invoices/products/${qs(params)}`),
  createSupplierInvoice: (body) => request('/supplier-invoices/', { method: 'POST', body }),
  deleteSupplierInvoice: (id) => request(`/supplier-invoices/${id}/`, { method: 'DELETE' }),
  partners: () => request('/partners/'),
  savePartner: (p) =>
    p.id ? request(`/partners/${p.id}/`, { method: 'PATCH', body: p }) : request('/partners/', { method: 'POST', body: p }),
  partnerBalances: () => request('/partners/balances/'),
  loans: (params) => request(`/loans/${qs(params)}`),
  loan: (id) => request(`/loans/${id}/`),
  createLoan: (l) => request('/loans/', { method: 'POST', body: l }),
  loanReturn: (id, body) => request(`/loans/${id}/returns/`, { method: 'POST', body }),
  audit: (params) => request(`/audit/${qs(params)}`),
}
