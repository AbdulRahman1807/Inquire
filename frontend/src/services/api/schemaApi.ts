import type { BackendDatabaseTable, SchemaNote, SchemaNotes } from '../../types/moduleA'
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

async function getSchemaNotes(connectionId: string): Promise<SchemaNotes> {
  const response = await httpClient.get<SchemaNotes>(`/connections/${connectionId}/notes`)
  return response.data
}

/** Adds or replaces one note. An empty note removes it. */
async function saveSchemaNote(connectionId: string, note: SchemaNote): Promise<void> {
  await httpClient.put(`/connections/${connectionId}/notes`, note)
}

export const schemaApi = { getConnectionTables, refreshSchema, getSchemaNotes, saveSchemaNote }
