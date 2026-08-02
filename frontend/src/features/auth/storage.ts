import type { AuthSession } from '../../types/moduleA'

const storageKey = 'inquire.moduleA.session'

export function saveSession(session: AuthSession): void {
  window.localStorage.setItem(storageKey, JSON.stringify(session))
}

export function loadSession(): AuthSession | null {
  const raw = window.localStorage.getItem(storageKey)
  if (!raw) {
    return null
  }

  try {
    return JSON.parse(raw) as AuthSession
  } catch {
    window.localStorage.removeItem(storageKey)
    return null
  }
}

export function clearSession(): void {
  window.localStorage.removeItem(storageKey)
}
