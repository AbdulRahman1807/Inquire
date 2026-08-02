import type { BackendDatabaseConnection, DatabaseConnection } from '../../types/moduleA'

const DIALECT_LABELS: Record<string, string> = {
  postgresql: 'PostgreSQL',
  mysql: 'MySQL',
  mssql: 'SQL Server',
  oracle: 'Oracle',
}

export function dialectLabel(dialect: string): string {
  return DIALECT_LABELS[dialect] ?? dialect
}

export function connectionStatusVariant(status: string): 'emerald' | 'rose' | 'default' {
  if (status === 'connected') return 'emerald'
  if (status === 'failed') return 'rose'
  return 'default'
}

export function toDatabaseConnection(
  backend: BackendDatabaseConnection,
  ownerNameById: Map<string, string>,
): DatabaseConnection {
  return {
    id: backend.id,
    name: backend.name,
    engine: dialectLabel(backend.dialect),
    host: backend.host,
    status: backend.status,
    owner: backend.owner_id ? ownerNameById.get(backend.owner_id) ?? backend.owner_id : '—',
    lastSync: backend.last_synced_at
      ? new Date(backend.last_synced_at).toLocaleString()
      : 'Never',
  }
}
