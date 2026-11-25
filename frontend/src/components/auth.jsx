import { useEffect } from 'react'
import { Navigate } from 'react-router-dom'
import { useToast } from './ui'
import { useUser } from '../lib/user'

/** Garde de route : une page admin ouverte par son adresse renvoie la vendeuse au tableau de bord. */
export function RequireAdmin({ children }) {
  const { isAdmin } = useUser()
  const toast = useToast()
  useEffect(() => {
    if (!isAdmin) toast('Page réservée à l’administrateur', 'danger')
  }, [isAdmin, toast])
  return isAdmin ? children : <Navigate to="/" replace />
}
