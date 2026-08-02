import type { BackendDatabaseTable } from '../../types/moduleA'
import { httpClient } from './httpClient'

/**
 * Deliberately different names from the mock's `getSchema` -- the real
 * endpoint is scoped per-connection (GET /connections/{id}/tables), not a
 * single global flat list, so SchemaExplorerPage calls this directly with a
 * selected connection id rather than going through the old no-arg hook.
 */
async function getConnectionTables(connectionId: string, search?: string): Promise<BackendDatabaseTable[]> {
  const response = await httpClient.get<BackendDatabaseTable[]>(`/connections/${connectionId}/tables`, {
    params: search ? { search } : undefined,
  })
  return response.data
}

async function refreshSchema(connectionId: string): Promise<void> {
  await httpClient.post(`/connections/${connectionId}/refresh`)
}

export const schemaApi = { getConnectionTables, refreshSchema }
