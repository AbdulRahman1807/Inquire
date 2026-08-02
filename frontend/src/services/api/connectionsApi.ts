import type { BackendConnectionOption } from '../../types'
import type {
  BackendConnectionTestResponse,
  BackendDatabaseConnection,
  ConnectionFormInput,
} from '../../types/moduleA'
import { httpClient } from './httpClient'

/**
 * Deliberately named differently from `getConnections` below -- this is a
 * narrow read used only to populate the workspace's new-conversation
 * connection picker, kept separate so the two can evolve independently.
 */
async function listConnectionOptions(): Promise<BackendConnectionOption[]> {
  const response = await httpClient.get<BackendConnectionOption[]>('/connections')
  return response.data
}

/** Real admin Connections page data. */
async function getConnections(): Promise<BackendDatabaseConnection[]> {
  const response = await httpClient.get<BackendDatabaseConnection[]>('/connections')
  return response.data
}

async function createConnection(data: ConnectionFormInput): Promise<BackendDatabaseConnection> {
  const response = await httpClient.post<BackendDatabaseConnection>('/connections', data)
  return response.data
}

async function updateConnection(
  id: string,
  data: Partial<Omit<ConnectionFormInput, 'dialect'>>,
): Promise<BackendDatabaseConnection> {
  const response = await httpClient.patch<BackendDatabaseConnection>(`/connections/${id}`, data)
  return response.data
}

async function deleteConnection(id: string): Promise<void> {
  await httpClient.delete(`/connections/${id}`)
}

async function testConnection(id: string): Promise<BackendConnectionTestResponse> {
  const response = await httpClient.post<BackendConnectionTestResponse>(`/connections/${id}/test`)
  return response.data
}

async function refreshConnectionSchema(id: string): Promise<void> {
  await httpClient.post(`/connections/${id}/refresh`)
}

export const connectionsApi = {
  listConnectionOptions,
  getConnections,
  createConnection,
  updateConnection,
  deleteConnection,
  testConnection,
  refreshConnectionSchema,
}
