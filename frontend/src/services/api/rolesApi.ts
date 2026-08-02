import type { BackendRole } from '../../types/moduleA'
import { httpClient } from './httpClient'

export type RoleFormInput = {
  name: string
  description: string
  permission_codes: string[]
}

export type RoleUpdateInput = {
  description?: string
  permission_codes?: string[]
}

/** Real admin Roles page data. */
async function getRoles(): Promise<BackendRole[]> {
  const response = await httpClient.get<BackendRole[]>('/roles')
  return response.data
}

async function createRole(data: RoleFormInput): Promise<BackendRole> {
  const response = await httpClient.post<BackendRole>('/roles', data)
  return response.data
}

async function updateRole(id: string, data: RoleUpdateInput): Promise<BackendRole> {
  const response = await httpClient.patch<BackendRole>(`/roles/${id}`, data)
  return response.data
}

async function deleteRole(id: string): Promise<void> {
  await httpClient.delete(`/roles/${id}`)
}

export const rolesApi = { getRoles, createRole, updateRole, deleteRole }
