import type { AuditLog, BackendAuditLog } from '../../types/moduleA'

export function toAuditLog(backend: BackendAuditLog, actorNameById: Map<string, string>): AuditLog {
  return {
    id: backend.id,
    eventType: backend.event_type,
    actorLabel: backend.actor_id ? actorNameById.get(backend.actor_id) ?? backend.actor_id : 'System',
    resourceId: backend.resource_id,
    metadata: backend.event_metadata,
    createdAt: new Date(backend.created_at).toLocaleString(),
  }
}
