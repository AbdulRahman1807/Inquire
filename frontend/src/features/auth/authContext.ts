import { createContext } from 'react'
import type { AppUser } from '../../types/moduleA'

export type AuthContextValue = {
  user: AppUser | null
  token: string | null
  isAuthenticated: boolean
  isInitializing: boolean
  login: (email: string, password: string) => Promise<void>
  register: (fullName: string, email: string, password: string) => Promise<void>
  logout: () => void
  hasPermission: (code: string) => boolean
}

export const AuthContext = createContext<AuthContextValue | null>(null)
