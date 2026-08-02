import { useState } from 'react'
import { ShieldCheck } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card, CardHeader } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { PageContainer } from '../../components/layout/PageContainer'
import { PageHeader } from '../../components/ui/PageHeader'
import { StatusNotice } from '../../components/ui/StatusNotice'
import { Modal } from '../../components/common/Modal'
import { useToast } from '../../components/common/ToastContext'
import { apiClient } from '../../services/api/client'
import { useRolesData, useUsersData } from '../../services/api/hooks'
import { extractErrorMessage } from '../../lib/apiErrors'
import type { BackendUser } from '../../types/moduleA'
import { toManagedUser } from './adapters'

export function UsersPage() {
  const { data: usersRaw, error, isLoading, refetch } = useUsersData()
  const { data: roles } = useRolesData()
  const { addToast } = useToast()

  const [managingUser, setManagingUser] = useState<BackendUser | null>(null)
  const [pendingRoleId, setPendingRoleId] = useState<string | null>(null)

  const users = usersRaw.map(toManagedUser)

  const toggleRole = async (roleId: string, currentlyHeld: boolean) => {
    if (!managingUser) return
    setPendingRoleId(roleId)
    try {
      const updated = currentlyHeld
        ? await apiClient.revokeRole(managingUser.id, roleId)
        : await apiClient.assignRole(managingUser.id, roleId)
      setManagingUser(updated)
      refetch()
    } catch (err) {
      addToast('Update failed', extractErrorMessage(err, 'Could not change this role.'), 'error')
    } finally {
      setPendingRoleId(null)
    }
  }

  return (
    <PageContainer>
      <PageHeader
        description="Manage platform identities and role assignments for Inquire access."
        title="User Management"
      />
      <StatusNotice error={error} />
      <Card>
        <CardHeader description="Live user directory from the Inquire backend." title="Users" />
        <DataTable headers={['Name', 'Email', 'Roles', 'Status', 'Actions']} isLoading={isLoading}>
          {users.map((user) => (
            <tr key={user.id}>
              <td className="px-5 py-4 font-medium text-slate-950 dark:text-zinc-100">{user.name}</td>
              <td className="px-5 py-4 text-slate-600 dark:text-zinc-400">{user.email}</td>
              <td className="px-5 py-4">
                <div className="flex flex-wrap gap-1.5">
                  {user.roles.length === 0 ? (
                    <span className="text-xs text-slate-400 dark:text-zinc-500">No roles</span>
                  ) : (
                    user.roles.map((r) => (
                      <Badge key={r.id} variant="default">
                        {r.name}
                      </Badge>
                    ))
                  )}
                </div>
              </td>
              <td className="px-5 py-4">
                <Badge variant={user.isActive ? 'emerald' : 'rose'}>
                  {user.isActive ? 'Active' : 'Inactive'}
                </Badge>
              </td>
              <td className="px-5 py-4">
                <Button
                  onClick={() => setManagingUser(usersRaw.find((u) => u.id === user.id) ?? null)}
                  type="button"
                  variant="ghost"
                  size="sm"
                  leftIcon={<ShieldCheck aria-hidden="true" size={16} />}
                >
                  Manage roles
                </Button>
              </td>
            </tr>
          ))}
        </DataTable>
      </Card>

      <Modal
        description={managingUser?.email}
        isOpen={Boolean(managingUser)}
        onClose={() => setManagingUser(null)}
        title={`Manage roles${managingUser ? ` — ${managingUser.full_name}` : ''}`}
      >
        <div className="grid gap-2">
          {roles.map((role) => {
            const held = managingUser?.roles.some((r) => r.id === role.id) ?? false
            return (
              <label
                className="flex cursor-pointer items-center justify-between rounded-md border border-slate-200 px-4 py-3 text-sm dark:border-zinc-800"
                key={role.id}
              >
                <div>
                  <p className="font-medium text-slate-950 dark:text-zinc-100">{role.name}</p>
                  <p className="text-xs text-slate-500 dark:text-zinc-500">{role.description}</p>
                </div>
                <input
                  checked={held}
                  className="h-4 w-4 accent-cyan-600 dark:accent-cyan-500"
                  disabled={pendingRoleId === role.id}
                  onChange={() => toggleRole(role.id, held)}
                  type="checkbox"
                />
              </label>
            )
          })}
        </div>
      </Modal>
    </PageContainer>
  )
}
