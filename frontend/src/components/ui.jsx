import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { X, Check, AlertCircle } from 'lucide-react'

export function Badge({ tone = 'ok', children }) {
  return <span className={`badge badge--${tone}`}>{children}</span>
}

export function Brand({ brand, name, color, image, size }) {
  if (image) {
    return <img className={`brandmark brandmark--img ${size ? `brandmark--${size}` : ''}`} src={image} alt="" width="34" height="34" loading="lazy" />
  }
  const initials = (brand || name || '?')
    .split(/[\s-]+/)
    .map((w) => w[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()
  return (
    <span className={`brandmark ${size ? `brandmark--${size}` : ''}`} style={{ '--c': color || 'var(--officine)' }} aria-hidden>
      {initials}
    </span>
  )
}

export function Modal({ title, onClose, children, footer, wide }) {
  const ref = useRef(null)
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    ref.current?.querySelector('input, select, textarea, button')?.focus()
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? 'modal--wide' : ''}`} role="dialog" aria-modal="true" aria-label={title} ref={ref}>
        <header className="modal__head">
          <h2>{title}</h2>
          <button className="iconbtn" onClick={onClose} aria-label="Fermer">
            <X size={18} />
          </button>
        </header>
        <div className="modal__body">{children}</div>
        {footer && <footer className="modal__foot">{footer}</footer>}
      </div>
    </div>
  )
}

export function Field({ label, error, hint, children, span }) {
  return (
    <label className={`field ${span ? `field--span${span}` : ''} ${error ? 'has-error' : ''}`}>
      <span className="field__label">{label}</span>
      {children}
      {error ? <span className="field__error">{error}</span> : hint && <span className="field__hint">{hint}</span>}
    </label>
  )
}

export function Empty({ icon: Icon, title, children, action }) {
  return (
    <div className="empty">
      {Icon && <Icon size={28} strokeWidth={1.6} />}
      <strong>{title}</strong>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}

export function Loader({ variant = 'rows' }) {
  return (
    <div className="skeleton" role="status" aria-label="Chargement…">
      {variant === 'page' && (
        <>
          <i className="skeleton__title" />
          <div className="skeleton__cards"><i /><i /><i /></div>
        </>
      )}
      <div className={variant === 'page' ? 'card card--flush skeleton__rows' : 'skeleton__rows'}>
        {Array.from({ length: 6 }, (_, k) => <i key={k} />)}
      </div>
    </div>
  )
}

const ToastCtx = createContext(() => {})
export const useToast = () => useContext(ToastCtx)

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([])
  const push = useCallback((message, tone = 'ok') => {
    const id = Math.random()
    setToasts((t) => [...t, { id, message, tone }])
    // Les erreurs restent le temps d'être lues (environ 60 ms par caractère, 6 s au moins).
    const duration = tone === 'ok' ? 3200 : Math.max(6000, String(message).length * 60)
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), duration)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast--${t.tone}`}>
            {t.tone === 'ok' ? <Check size={16} /> : <AlertCircle size={16} />}
            {t.message}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

export function useFetch(fn, deps = []) {
  const [state, setState] = useState({ data: null, loading: true, error: null })
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    setState((s) => ({ ...s, loading: true }))
    fn()
      .then((data) => alive && setState({ data, loading: false, error: null }))
      .catch((error) => alive && setState({ data: null, loading: false, error }))
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])
  return { ...state, reload: () => setTick((t) => t + 1) }
}

export function ErrorState({ error, onRetry }) {
  return (
    <Empty icon={AlertCircle} title="Impossible de charger les données" action={onRetry && <button className="btn" onClick={onRetry}>Réessayer</button>}>
      {error?.message}. Vérifiez que le serveur Django tourne sur le port 8000.
    </Empty>
  )
}

/** Après un enregistrement refusé, place le curseur sur le premier champ en erreur. */
export function useFocusFirstError(errors, formId) {
  useEffect(() => {
    if (!Object.keys(errors).length) return
    document.querySelector(`#${formId} .has-error :is(input, select, textarea)`)?.focus()
  }, [errors, formId])
}
