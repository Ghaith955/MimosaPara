import { useState } from 'react'
import { api } from '../lib/api'
import { Field, Modal, useToast, useFocusFirstError } from './ui'

/** Formulaire « changer mon mot de passe » : ancien, nouveau, confirmation. */
export function PasswordFields({ formId, onDone }) {
  const toast = useToast()
  const [form, setForm] = useState({ old_password: '', new_password: '', confirm: '' })
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const err = (k) => errors[k]?.[0]
  useFocusFirstError(errors, formId)

  async function submit(e) {
    e.preventDefault()
    if (form.new_password !== form.confirm) {
      setErrors({ confirm: ['Les deux mots de passe ne sont pas identiques.'] })
      return
    }
    setSaving(true)
    setErrors({})
    try {
      const user = await api.changePassword({ old_password: form.old_password, new_password: form.new_password })
      toast('Mot de passe changé')
      onDone(user)
    } catch (er) {
      setErrors(er.fields || {})
      toast(er.message, 'danger')
      setSaving(false)
    }
  }

  return (
    <form id={formId} className="form form--single" onSubmit={submit} autoComplete="off">
      <Field label="Mot de passe actuel" error={err('old_password')}>
        <input type="password" required autoComplete="current-password" value={form.old_password} onChange={set('old_password')} />
      </Field>
      <Field label="Nouveau mot de passe" error={err('new_password')} hint="10 caractères minimum, pas uniquement des chiffres.">
        <input type="password" required autoComplete="new-password" value={form.new_password} onChange={set('new_password')} />
      </Field>
      <Field label="Confirmer le nouveau mot de passe" error={err('confirm')}>
        <input type="password" required autoComplete="new-password" value={form.confirm} onChange={set('confirm')} />
      </Field>
      <button className="btn btn--primary" disabled={saving}>{saving ? 'Enregistrement…' : 'Changer le mot de passe'}</button>
    </form>
  )
}

export default function PasswordModal({ onClose, onDone }) {
  return (
    <Modal title="Changer mon mot de passe" onClose={onClose}>
      <PasswordFields formId="password-form" onDone={(u) => { onDone?.(u); onClose() }} />
    </Modal>
  )
}
