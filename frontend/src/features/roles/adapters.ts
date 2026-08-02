import type { BackendRole, BackendUser, RoleDefinition } from '../../types/moduleA'

export function toRoleDefinition(backend: BackendRole, users: BackendUser[]): RoleDefinition {
  return {
    id: backend.id,
    name: backend.name,
    description: backend.description,
    users: users.filter((u) => u.roles.some((r) => r.id === backend.id)).length,
    permissions: backend.permissions.map((p) => p.code),
    isSystem: backend.is_system,
  }
}
