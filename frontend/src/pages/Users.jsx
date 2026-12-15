import { useState } from 'react'
import { Plus, UserCog } from 'lucide-react'
import { api } from '../lib/api'
import { dateTime } from '../lib/format'
import { Badge, Empty, ErrorState, Field, Loader, Modal, useFetch, useToast, useFocusFirstError } from '../components/ui'
import { useUser } from '../lib/user'

export default function Users() {
  const me = useUser()
  const toast = useToast()
  const { data, loading, error, reload } = useFetch(api.users)
  const [editing, setEditing] = useState(null)

  async function toggleActive(u) {
    try {
      await api.saveUser({ id: u.id, is_active: !u.is_active })
      toast(u.is_active ? `Compte « ${u.username} » désactivé` : `Compte « ${u.username} » réactivé`)
      reload()
    } catch (err) {
      toast(err.message, 'danger')
    }
  }

  return (
    <div className="page">
      <header className="pagehead">
        <div>
          <h1>Utilisateurs</h1>
          <p className="pagehead__sub">Comptes de l’administrateur et des vendeuses</p>
        </div>
        <div className="pagehead__actions">
          <button className="btn btn--primary" onClick={() => setEditing({})}>
            <Plus size={17} /> Nouvel utilisateur
          </button>
        </div>
      </header>

      <article className="card card--flush">
        {loading && !data ? (
          <Loader />
        ) : error ? (
          <ErrorState error={error} onRetry={reload} />
        ) : data.length === 0 ? (
          <Empty icon={UserCog} title="Aucun utilisateur" />
        ) : (
          <div className="tablewrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Identifiant</th>
                  <th>Nom</th>
                  <th>Rôle</th>
                  <th>Code opérateur</th>
                  <th>État</th>
                  <th>Dernière connexion</th>
                  <th><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {data.map((u) => (
                  <tr key={u.id} className={u.is_active ? '' : 'is-muted'}>
                    <td className="nowrap"><strong>{u.username}</strong>{u.id === me.id && <small className="muted"> (vous)</small>}</td>
                    <td>{u.full_name}</td>
                    <td><Badge tone={u.role === 'admin' ? 'ok' : 'neutral'}>{u.role_label}</Badge></td>
                    <td className="num">{u.operator_code || <span className="muted">—</span>}</td>
                    <td>{u.is_active ? <span>Actif</span> : <Badge tone="danger">Désactivé</Badge>}</td>
                    <td className="muted nowrap">{u.last_login ? dateTime(u.last_login) : 'Jamais'}</td>
                    <td className="right nowrap">
                      <button className="btn btn--ghost btn--small" onClick={() => setEditing(u)}>Modifier</button>{' '}
                      {u.id !== me.id && (
                        <button className={`btn btn--small ${u.is_active ? 'btn--danger-ghost' : 'btn--ghost'}`} onClick={() => toggleActive(u)}>
                          {u.is_active ? 'Désactiver' : 'Réactiver'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>

      {editing && (
        <UserEditor user={editing} isSelf={editing.id === me.id} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload() }} />
      )}
    </div>
  )
}

function UserEditor({ user, isSelf, onClose, onSaved }) {
  const toast = useToast()
  const isNew = !user.id
  const [form, setForm] = useState({ username: '', first_name: '', last_name: '', role: 'vendeuse', password: '', operator_code: '', ...user })
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const err = (k) => errors[k]?.[0]
  useFocusFirstError(errors, 'user-form')

  async function save(e) {
    e.preventDefault()
    setSaving(true)
    setErrors({})
    const body = { id: form.id, first_name: form.first_name, last_name: form.last_name, role: form.role, operator_code: form.operator_code || '' }
    if (isNew) body.username = form.username
    if (form.password) body.password = form.password
    try {
      await api.saveUser(body)
      toast(isNew ? `Compte « ${form.username} » créé` : 'Compte enregistré')
      onSaved()
    } catch (er) {
      setErrors(er.fields || {})
      toast(er.message, 'danger')
      setSaving(false)
    }
  }

  return (
    <Modal
      title={isNew ? 'Nouvel utilisateur' : user.username}
      onClose={onClose}
      footer={
        <>
          <span className="spacer" />
          <button type="button" className="btn btn--ghost" onClick={onClose}>Annuler</button>
          <button className="btn btn--primary" form="user-form" disabled={saving}>
            {saving ? 'Enregistrement…' : isNew ? 'Créer le compte' : 'Enregistrer'}
          </button>
        </>
      }
    >
      <form id="user-form" className="form" onSubmit={save} autoComplete="off">
        {isNew && (
          <Field label="Identifiant de connexion" error={err('username')} span={2}>
            <input required value={form.username} onChange={set('username')} autoComplete="off" spellCheck={false} maxLength={150} />
          </Field>
        )}
        <Field label="Prénom" error={err('first_name')}>
          <input value={form.first_name} onChange={set('first_name')} maxLength={150} />
        </Field>
        <Field label="Nom" error={err('last_name')}>
          <input value={form.last_name} onChange={set('last_name')} maxLength={150} />
        </Field>
        <Field label="Code opérateur" error={err('operator_code')} hint="Tapé sur les réceptions pour dire qui a saisi. Ex. R12" span={2}>
          <input className="recv__code" value={form.operator_code || ''} onChange={(e) => setForm((f) => ({ ...f, operator_code: e.target.value.toUpperCase() }))}
            maxLength={10} autoComplete="off" spellCheck={false} />
        </Field>
        <Field
          label="Rôle"
          error={err('role')}
          hint={isSelf ? 'Vous ne pouvez pas retirer vos propres droits.' : 'Administrateur : tout l’accès. Vendeuse : ventes, réceptions, prêts, produits.'}
          span={2}
        >
          <select value={form.role} onChange={set('role')} disabled={isSelf}>
            <option value="vendeuse">Vendeuse</option>
            <option value="admin">Administrateur</option>
          </select>
        </Field>
        <Field
          label={isNew ? 'Mot de passe' : 'Nouveau mot de passe'}
          error={err('password')}
          hint={isNew ? 'Au moins 10 caractères, pas uniquement des chiffres.' : 'Laisser vide pour ne pas le changer.'}
          span={2}
        >
          <input type="password" required={isNew} value={form.password} onChange={set('password')} autoComplete="new-password" />
        </Field>
      </form>
    </Modal>
  )
}
