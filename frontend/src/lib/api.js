const BASE = '/api'

function csrfToken() {
  return document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] || ''
}

async function request(path, options = {}) {
  const method = options.method || 'GET'
  const isForm = options.body instanceof FormData
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    credentials: 'same-origin',
    headers: {
      ...(isForm ? {} : { 'Content-Type': 'application/json' }),
      ...(method !== 'GET' ? { 'X-CSRFToken': decodeURIComponent(csrfToken()) } : {}),
    },
    body: isForm ? options.body : options.body ? JSON.stringify(options.body) : undefined,
  })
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

function firstError(data) {
  if (!data || typeof data !== 'object') return null
  const v = Object.values(data)[0]
  return Array.isArray(v) ? v[0] : typeof v === 'string' ? v : null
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
}
