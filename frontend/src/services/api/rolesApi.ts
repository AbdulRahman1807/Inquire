import type { BackendRole, TableAccess } from '../../types/moduleA'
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

async function getTableAccess(roleId: string, connectionId: string): Promise<TableAccess> {
  const response = await httpClient.get<TableAccess>(`/roles/${roleId}/table-access/${connectionId}`)
  return response.data
}

async function setTableAccess(roleId: string, connectionId: string, data: TableAccess): Promise<void> {
  await httpClient.put(`/roles/${roleId}/table-access/${connectionId}`, data)
}

export const rolesApi = { getRoles, createRole, updateRole, deleteRole, getTableAccess, setTableAccess }
