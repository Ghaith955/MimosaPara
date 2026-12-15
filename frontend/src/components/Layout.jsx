import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import PasswordModal from './PasswordForm'
import {
  LayoutGrid,
  Package,
  ArrowLeftRight,
  ReceiptText,
  UsersRound,
  Settings2,
  UserCog,
  PackageCheck,
  Handshake,
  Building2,
  ScrollText,
  FileSpreadsheet,
  CalendarClock,
  Truck,
  Search,
  Bell,
  Menu,
  ExternalLink,
  LogOut,
  KeyRound,
  Wallet,
} from 'lucide-react'

const NAV = [
  { to: '/', label: 'Tableau de bord', icon: LayoutGrid, end: true },
  { to: '/produits', label: 'Produits', icon: Package },
  { to: '/mouvements', label: 'Mouvements', icon: ArrowLeftRight },
  { to: '/factures', label: 'Factures', icon: ReceiptText },
  { to: '/clients', label: 'Clients', icon: UsersRound },
  { to: '/receptions', label: 'Réceptions', icon: PackageCheck },
  { to: '/prets', label: 'Prêts', icon: Handshake },
  { to: '/partenaires', label: 'Partenaires', icon: Building2 },
  { to: '/peremptions', label: 'Péremptions', icon: CalendarClock },
  { to: '/fournisseurs', label: 'Fournisseurs', icon: Truck },
]

// Pages de l'admin : absentes du menu de la vendeuse (et gardées par RequireAdmin côté routes).
const ADMIN_NAV = [
  { to: '/recettes', label: 'Recettes', icon: Wallet },
  { to: '/factures-fournisseurs', label: 'Factures fournisseurs', icon: FileSpreadsheet },
  { to: '/utilisateurs', label: 'Utilisateurs', icon: UserCog },
  { to: '/parametres', label: 'Paramètres', icon: Settings2 },
  { to: '/journal', label: 'Journal d’audit', icon: ScrollText },
]

export const APP_NAME = 'Mimosa Para'
export const AUTHOR = 'Ghaith Chaabi'

export function Signature({ className = '' }) {
  return (
    <p className={`signature ${className}`}>
      Conçu et développé par <strong>{AUTHOR}</strong>
    </p>
  )
}

export function Logo() {
  return (
    <span className="logo">
      <svg viewBox="0 0 32 32" width="30" height="30" aria-hidden>
        <rect width="32" height="32" rx="9" fill="var(--officine)" />
        <path d="M13 7h6v6h6v6h-6v6h-6v-6H7v-6h6z" fill="var(--mint)" />
      </svg>
      <span>{APP_NAME}</span>
    </span>
  )
}

export default function Layout({ user, onLogout }) {
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const [passwordOpen, setPasswordOpen] = useState(false)
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [alerts, setAlerts] = useState(0)

  // Lots périmés ou à moins de 30 jours : relu à chaque changement de page.
  useEffect(() => {
    api.lots({ within: 30 }).then((lots) => setAlerts(lots.length)).catch(() => {})
  }, [pathname])

  useEffect(() => {
    if (!open) return
    const onKey = (e) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  const submit = (e) => {
    e.preventDefault()
    navigate(`/produits?q=${encodeURIComponent(q.trim())}`)
  }

  return (
    <div className={`shell ${open ? 'nav-open' : ''}`}>
      <a className="skip" href="#contenu">Aller au contenu</a>
      <aside className="sidebar">
        <Logo />
        <nav aria-label="Navigation principale">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} onClick={() => setOpen(false)} className="navlink">
              <Icon size={19} strokeWidth={1.8} />
              {label}
            </NavLink>
          ))}
          {user.role === 'admin' && (
            <>
              <span className="navgroup">Administration</span>
              {ADMIN_NAV.map(({ to, label, icon: Icon }) => (
                <NavLink key={to} to={to} onClick={() => setOpen(false)} className="navlink">
                  <Icon size={19} strokeWidth={1.8} />
                  {label}
                </NavLink>
              ))}
            </>
          )}
        </nav>
        {user.is_staff && (
          <a className="sidebar__admin" href="/admin/" target="_blank" rel="noreferrer">
            Administration Django <ExternalLink size={14} />
          </a>
        )}
        <Signature />
      </aside>
      <div className="scrim" onClick={() => setOpen(false)} aria-hidden="true" />

      <div className="main">
        <header className="topbar">
          <button className="iconbtn menu-toggle" onClick={() => setOpen(true)} aria-label="Ouvrir le menu">
            <Menu size={20} />
          </button>
          <form className="search" onSubmit={submit} role="search">
            <Search size={17} />
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Produit, marque ou code-barres…"
              autoComplete="off"
              spellCheck={false}
              aria-label="Rechercher un produit"
            />
          </form>
          <button
            className="iconbtn iconbtn--ring"
            aria-label={alerts ? `Péremptions : ${alerts} lot${alerts > 1 ? 's' : ''} à moins de 30 jours` : 'Péremptions : rien d’urgent'}
            title={alerts ? `${alerts} lot${alerts > 1 ? 's' : ''} à moins de 30 jours` : 'Rien d’urgent'}
            onClick={() => navigate('/peremptions')}
          >
            <Bell size={18} />
            {alerts > 0 && <i className="ping" />}
          </button>
          <div className="user">
            <span className="user__avatar">{user.name.slice(0, 2).toUpperCase()}</span>
            <span className="user__meta">
              <strong>{user.name}</strong>
              <small>{user.role_label}</small>
            </span>
            <button className="iconbtn" onClick={() => setPasswordOpen(true)} aria-label="Changer mon mot de passe" title="Changer mon mot de passe">
              <KeyRound size={18} />
            </button>
            <button className="iconbtn" onClick={onLogout} aria-label="Se déconnecter" title="Se déconnecter">
              <LogOut size={18} />
            </button>
          </div>
        </header>
        <main className="content" id="contenu" tabIndex={-1}>
          <Outlet />
        </main>
        {passwordOpen && <PasswordModal onClose={() => setPasswordOpen(false)} />}
      </div>
    </div>
  )
}
