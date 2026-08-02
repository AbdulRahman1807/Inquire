import type { BackendUser } from '../../types/moduleA'
import { httpClient } from './httpClient'

/** Real admin Users page data. */
async function getUsers(): Promise<BackendUser[]> {
  const response = await httpClient.get<BackendUser[]>('/users')
  return response.data
}

async function assignRole(userId: string, roleId: string): Promise<BackendUser> {
  const response = await httpClient.post<BackendUser>(`/users/${userId}/roles/${roleId}`)
  return response.data
}

async function revokeRole(userId: string, roleId: string): Promise<BackendUser> {
  const response = await httpClient.delete<BackendUser>(`/users/${userId}/roles/${roleId}`)
  return response.data
}

export const usersApi = { getUsers, assignRole, revokeRole }
