import { createContext, useContext } from 'react'

export const UserContext = createContext(null)

/** L'utilisateur connecté et son rôle : { role: 'admin' | 'vendeuse', isAdmin, … } */
export function useUser() {
  const user = useContext(UserContext)
  return { ...user, isAdmin: user?.role === 'admin' }
}
