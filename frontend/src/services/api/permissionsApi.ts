import type { BackendPermission } from '../../types/moduleA'
import { httpClient } from './httpClient'

async function getPermissions(): Promise<BackendPermission[]> {
  const response = await httpClient.get<BackendPermission[]>('/permissions')
  return response.data
}

export const permissionsApi = { getPermissions }
