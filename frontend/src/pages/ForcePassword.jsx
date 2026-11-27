import { LogOut, ShieldCheck } from 'lucide-react'
import { Logo, Signature } from '../components/Layout'
import { PasswordFields } from '../components/PasswordForm'

/** Première connexion (mot de passe donné par quelqu'un d'autre) : changement obligatoire avant d'entrer. */
export default function ForcePassword({ user, onDone, onLogout }) {
  return (
    <div className="login login--single">
      <main className="login__panel">
        <div className="login__form">
          <div className="login__mobilelogo login__mobilelogo--always"><Logo /></div>
          <h1><ShieldCheck size={26} /> Choisissez votre mot de passe</h1>
          <p className="muted">
            Bonjour {user.name}. Le mot de passe que vous venez d’utiliser vous a été donné : pour la sécurité
            de la parapharmacie, remplacez-le maintenant par un mot de passe que vous seul connaissez.
          </p>
          <PasswordFields formId="force-password-form" onDone={onDone} />
          <button type="button" className="btn btn--ghost" onClick={onLogout}><LogOut size={16} /> Se déconnecter</button>
        </div>
        <Signature className="signature--login" />
      </main>
    </div>
  )
}
