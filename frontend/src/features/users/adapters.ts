import type { BackendUser, ManagedUser } from '../../types/moduleA'

export function toManagedUser(backend: BackendUser): ManagedUser {
  return {
    id: backend.id,
    email: backend.email,
    name: backend.full_name,
    isActive: backend.is_active,
    roles: backend.roles.map((r) => ({ id: r.id, name: r.name })),
  }
}
