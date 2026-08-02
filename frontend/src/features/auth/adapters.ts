import type { AppUser, BackendUser, UserRole } from '../../types/moduleA'

const KNOWN_ROLES: readonly UserRole[] = [
  'Platform Admin',
  'Database Admin',
  'Auditor',
  'Analyst',
]

function toUserRole(name: string | undefined): UserRole {
  const match = KNOWN_ROLES.find((role) => role === name)
  return match ?? 'Analyst'
}

/**
 * Maps the real backend's user shape onto the app-facing `AppUser` type the
 * rest of the UI already expects (Topbar, UsersPage, ...) -- those consumers
 * are still mock-backed today and shouldn't need to change just because
 * auth went real. Backend roles are free-form strings; anything that isn't
 * one of the four the UI knows about falls back to "Analyst".
 */
export function toAppUser(backendUser: BackendUser): AppUser {
  return {
    id: backendUser.id,
    name: backendUser.full_name,
    email: backendUser.email,
    role: backendUser.is_superuser ? 'Platform Admin' : toUserRole(backendUser.roles[0]?.name),
    status: backendUser.is_active ? 'Active' : 'Suspended',
    lastActive: new Date().toISOString(),
    permissions: [...new Set(backendUser.roles.flatMap((role) => role.permissions.map((p) => p.code)))],
    isSuperuser: backendUser.is_superuser,
  }
}
