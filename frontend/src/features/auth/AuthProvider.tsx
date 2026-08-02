import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { apiClient } from '../../services/api/client'
import type { AuthSession } from '../../types/moduleA'
import { toAppUser } from './adapters'
import { AuthContext, type AuthContextValue } from './authContext'
import { clearSession, loadSession, saveSession } from './storage'

type AuthProviderProps = {
  children: ReactNode
}

export function AuthProvider({ children }: AuthProviderProps) {
  const [session, setSession] = useState<AuthSession | null>(null)
  const [isInitializing, setIsInitializing] = useState(true)

  // Revalidate any stored session against the backend on boot -- unlike the
  // old mock token, a real JWT can genuinely be stale or expired by the
  // time the app reloads.
  useEffect(() => {
    let cancelled = false

    async function revalidate() {
      const stored = loadSession()
      if (!stored) {
        if (!cancelled) {
          setIsInitializing(false)
        }
        return
      }

      try {
        const backendUser = await apiClient.getCurrentUser()
        if (cancelled) {
          return
        }
        const refreshed: AuthSession = { token: stored.token, user: toAppUser(backendUser) }
        saveSession(refreshed)
        setSession(refreshed)
      } catch {
        if (!cancelled) {
          clearSession()
          setSession(null)
        }
      } finally {
        if (!cancelled) {
          setIsInitializing(false)
        }
      }
    }

    void revalidate()

    return () => {
      cancelled = true
    }
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const { access_token: token } = await apiClient.login({ email, password })
    const backendUser = await apiClient.getCurrentUser(token)
    const nextSession: AuthSession = { token, user: toAppUser(backendUser) }
    saveSession(nextSession)
    setSession(nextSession)
  }, [])

  const register = useCallback(
    async (fullName: string, email: string, password: string) => {
      await apiClient.register({ fullName, email, password })
      // Registration returns the created user but no token -- log the
      // caller straight in rather than sending them back to a login form
      // they just filled out the same details on.
      await login(email, password)
    },
    [login],
  )

  const logout = useCallback(() => {
    clearSession()
    setSession(null)
  }, [])

  const hasPermission = useCallback(
    (code: string) => Boolean(session?.user.isSuperuser) || Boolean(session?.user.permissions.includes(code)),
    [session],
  )

  const value = useMemo<AuthContextValue>(
    () => ({
      user: session?.user ?? null,
      token: session?.token ?? null,
      isAuthenticated: Boolean(session?.token),
      isInitializing,
      login,
      register,
      logout,
      hasPermission,
    }),
    [login, register, logout, session, isInitializing, hasPermission],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
