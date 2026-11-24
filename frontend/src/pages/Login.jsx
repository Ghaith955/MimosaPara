import { useState } from 'react'
import { Eye, EyeOff, LogIn } from 'lucide-react'
import { api } from '../lib/api'
import { Logo, Signature } from '../components/Layout'
import Blister from '../components/Blister'

export default function Login({ onLogin }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function signIn(user, pass) {
    setBusy(true)
    setError('')
    try {
      await api.me().catch(() => {}) // dépose le cookie CSRF
      onLogin(await api.login(user, pass))
    } catch (err) {
      setError(err.message)
      setPassword('')
    } finally {
      setBusy(false)
    }
  }

  const submit = (e) => {
    e.preventDefault()
    signIn(username, password)
  }

  return (
    <div className="login">
      <aside className="login__art" aria-hidden>
        <Logo />
        <div className="login__pack">
          <Blister
            cells={24}
            columns={6}
            segments={[
              { count: 15, tone: 'ok' },
              { count: 4, tone: 'warn' },
              { count: 1, tone: 'danger' },
            ]}
          />
        </div>
        <p className="login__tag">Chaque boîte comptée, chaque lot suivi jusqu’à sa date.</p>
      </aside>

      <main className="login__panel">
        <form className="login__form" onSubmit={submit}>
          <div className="login__mobilelogo"><Logo /></div>
          <h1>Connexion</h1>
          <p className="muted">Accédez au stock de la parapharmacie.</p>

          <label className="field">
            <span className="field__label">Identifiant</span>
            <input autoFocus autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
          </label>

          <label className="field">
            <span className="field__label">Mot de passe</span>
            <span className="pwd">
              <input
                type={show ? 'text' : 'password'}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <button type="button" className="iconbtn" onClick={() => setShow((s) => !s)} aria-label={show ? 'Masquer le mot de passe' : 'Afficher le mot de passe'}>
                {show ? <EyeOff size={17} /> : <Eye size={17} />}
              </button>
            </span>
          </label>

          {error && <p className="login__error" role="alert">{error}</p>}

          <button className="btn btn--primary login__submit" disabled={busy}>
            <LogIn size={17} /> {busy ? 'Connexion…' : 'Se connecter'}
          </button>
        </form>
        <Signature className="signature--login" />
      </main>
    </div>
  )
}
