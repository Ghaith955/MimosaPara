import { useCallback, useEffect, useState } from 'react'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { api } from './lib/api'
import Layout from './components/Layout'
import MovementModal from './components/MovementModal'
import { Loader, ToastProvider } from './components/ui'
import Dashboard from './pages/Dashboard'
import Products from './pages/Products'
import Movements from './pages/Movements'
import Expiry from './pages/Expiry'
import Suppliers from './pages/Suppliers'
import Invoices, { NewInvoice } from './pages/Invoices'
import InvoiceView from './pages/InvoiceView'
import Login from './pages/Login'

export default function App() {
  const [user, setUser] = useState(undefined) // undefined = vérification en cours
  const [movement, setMovement] = useState(null)
  const [refreshKey, setRefreshKey] = useState(0)

  const checkSession = useCallback(() => {
    api.me().then(setUser).catch(() => setUser(null))
  }, [])

  useEffect(() => {
    checkSession()
    window.addEventListener('auth:expired', checkSession)
    return () => window.removeEventListener('auth:expired', checkSession)
  }, [checkSession])

  const logout = async () => {
    await api.logout().catch(() => {})
    setMovement(null)
    setUser(null)
  }

  if (user === undefined) return <Loader />

  const openMovement = (initial = {}) => setMovement(initial)
  const shared = { onNewMovement: openMovement, refreshKey }

  return (
    <ToastProvider>
      {!user ? (
        <Login onLogin={setUser} />
      ) : (
        <BrowserRouter>
          <Routes>
            <Route element={<Layout user={user} onLogout={logout} />}>
              <Route index element={<Dashboard key={refreshKey} {...shared} />} />
              <Route path="produits" element={<Products {...shared} />} />
              <Route path="mouvements" element={<Movements {...shared} />} />
              <Route path="peremptions" element={<Expiry {...shared} />} />
              <Route path="fournisseurs" element={<Suppliers />} />
              <Route path="factures" element={<Invoices />} />
              <Route path="factures/nouvelle" element={<NewInvoice />} />
              <Route path="factures/:id" element={<InvoiceView />} />
            </Route>
          </Routes>
        </BrowserRouter>
      )}
      {user && movement && (
        <MovementModal initial={movement} onClose={() => setMovement(null)} onSaved={() => setRefreshKey((k) => k + 1)} />
      )}
    </ToastProvider>
  )
}
