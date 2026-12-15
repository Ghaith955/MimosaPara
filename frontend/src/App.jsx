import { useCallback, useEffect, useState } from 'react'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { api } from './lib/api'
import Layout from './components/Layout'
import AdjustmentModal from './components/AdjustmentModal'
import { Loader, ToastProvider } from './components/ui'
import Dashboard from './pages/Dashboard'
import Products from './pages/Products'
import Movements from './pages/Movements'
import Expiry from './pages/Expiry'
import Suppliers from './pages/Suppliers'
import Invoices, { NewInvoice } from './pages/Invoices'
import InvoiceView from './pages/InvoiceView'
import Clients from './pages/Clients'
import Receipts, { ReceiptPage } from './pages/Receipts'
import Loans, { LoanView, NewLoan } from './pages/Loans'
import Partners from './pages/Partners'
import Settings from './pages/Settings'
import Users from './pages/Users'
import Audit from './pages/Audit'
import Revenue from './pages/Revenue'
import SupplierInvoices, { NewSupplierInvoice, SupplierInvoiceView } from './pages/SupplierInvoices'
import { RequireAdmin } from './components/auth'
import { UserContext } from './lib/user'
import Login from './pages/Login'
import ForcePassword from './pages/ForcePassword'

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
      <UserContext.Provider value={user}>
      {!user ? (
        <Login onLogin={setUser} />
      ) : user.must_change_password ? (
        <ForcePassword user={user} onDone={setUser} onLogout={logout} />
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
              <Route path="clients" element={<Clients />} />
              <Route path="receptions" element={<Receipts />} />
              <Route path="receptions/nouveau" element={<ReceiptPage />} />
              <Route path="receptions/:id" element={<ReceiptPage />} />
              <Route path="prets" element={<Loans />} />
              <Route path="prets/nouveau" element={<NewLoan />} />
              <Route path="prets/:id" element={<LoanView />} />
              <Route path="partenaires" element={<Partners />} />
              <Route path="factures-fournisseurs" element={<RequireAdmin><SupplierInvoices /></RequireAdmin>} />
              <Route path="factures-fournisseurs/nouvelle" element={<RequireAdmin><NewSupplierInvoice /></RequireAdmin>} />
              <Route path="factures-fournisseurs/:id" element={<RequireAdmin><SupplierInvoiceView /></RequireAdmin>} />
              <Route path="parametres" element={<RequireAdmin><Settings /></RequireAdmin>} />
              <Route path="utilisateurs" element={<RequireAdmin><Users /></RequireAdmin>} />
              <Route path="journal" element={<RequireAdmin><Audit /></RequireAdmin>} />
              <Route path="recettes" element={<RequireAdmin><Revenue /></RequireAdmin>} />
            </Route>
          </Routes>
        </BrowserRouter>
      )}
      {user && movement && (
        <AdjustmentModal initial={movement} onClose={() => setMovement(null)} onSaved={() => setRefreshKey((k) => k + 1)} />
      )}
      </UserContext.Provider>
    </ToastProvider>
  )
}
