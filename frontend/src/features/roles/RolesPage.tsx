import { useState } from 'react'
import { ShieldPlus } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card, CardHeader } from '../../components/ui/Card'
import { PageContainer } from '../../components/layout/PageContainer'
import { PageHeader } from '../../components/ui/PageHeader'
import { StatusNotice } from '../../components/ui/StatusNotice'
import { TextInput } from '../../components/ui/TextInput'
import { Modal } from '../../components/common/Modal'
import { useToast } from '../../components/common/ToastContext'
import { apiClient } from '../../services/api/client'
import { usePermissionsData, useRolesData, useUsersData } from '../../services/api/hooks'
import { extractErrorMessage } from '../../lib/apiErrors'
import type { BackendRole } from '../../types/moduleA'
import { TableAccessEditor, type TableAccessByConnection } from './TableAccessEditor'
import { toRoleDefinition } from './adapters'

type RoleFormState = {
  name: string
  description: string
  permissionCodes: string[]
}

const EMPTY_FORM: RoleFormState = { name: '', description: '', permissionCodes: [] }

export function RolesPage() {
  const { data: rolesRaw, error, isLoading, refetch } = useRolesData()
  const { data: users } = useUsersData()
  const { data: permissions } = usePermissionsData()
  const { addToast } = useToast()

  const roles = rolesRaw.map((r) => toRoleDefinition(r, users))

  const [isFormOpen, setIsFormOpen] = useState(false)
  const [editing, setEditing] = useState<BackendRole | null>(null)
  const [form, setForm] = useState<RoleFormState>(EMPTY_FORM)
  const [tableAccess, setTableAccess] = useState<TableAccessByConnection>({})
  const [isSaving, setIsSaving] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<BackendRole | null>(null)

  const openCreate = () => {
    setEditing(null)
    setForm(EMPTY_FORM)
    setTableAccess({})
    setIsFormOpen(true)
  }

  const openEdit = (role: BackendRole) => {
    setEditing(role)
    setForm({
      name: role.name,
      description: role.description,
      permissionCodes: role.permissions.map((p) => p.code),
    })
    setTableAccess({})
    setIsFormOpen(true)
  }

  const togglePermission = (code: string) => {
    setForm((f) => ({
      ...f,
      permissionCodes: f.permissionCodes.includes(code)
        ? f.permissionCodes.filter((c) => c !== code)
        : [...f.permissionCodes, code],
    }))
  }

  const handleSubmit = async () => {
    setIsSaving(true)
    try {
      let role = editing
      if (editing) {
        await apiClient.updateRole(editing.id, {
          description: form.description,
          permission_codes: form.permissionCodes,
        })
      } else {
        role = await apiClient.createRole({
          name: form.name,
          description: form.description,
          permission_codes: form.permissionCodes,
        })
        // From here on this is an edit, so a retry after a failure below
        // doesn't try to create the role again.
        setEditing(role)
        refetch()
      }
      for (const [connectionId, access] of Object.entries(tableAccess)) {
        await apiClient.setTableAccess(role!.id, connectionId, access)
      }
      addToast(editing ? 'Role updated' : 'Role created', form.name, 'success')
      setIsFormOpen(false)
      refetch()
    } catch (err) {
      addToast('Save failed', extractErrorMessage(err, 'Could not save this role.'), 'error')
    } finally {
      setIsSaving(false)
    }
  }

  const handleDeleteConfirm = async () => {
    if (!deleteTarget) return
    try {
      await apiClient.deleteRole(deleteTarget.id)
      addToast('Role deleted', deleteTarget.name, 'info')
      setDeleteTarget(null)
      refetch()
    } catch (err) {
      addToast('Delete failed', extractErrorMessage(err, 'Could not delete this role.'), 'error')
    }
  }

  return (
    <PageContainer>
      <PageHeader
        action={
          <Button onClick={openCreate} type="button" leftIcon={<ShieldPlus aria-hidden="true" size={16} />}>
            New role
          </Button>
        }
        description="Define reusable permission bundles for database operations, schema access, and administrative control."
        title="Role Management"
      />
      <StatusNotice error={error} isLoading={isLoading} />
      <section className="grid gap-5 lg:grid-cols-2">
        {roles.map((role) => {
          const backend = rolesRaw.find((r) => r.id === role.id)
          return (
            <Card key={role.id}>
              <CardHeader
                action={
                  backend && (
                    <div className="flex items-center gap-2">
                      <Button onClick={() => openEdit(backend)} type="button" variant="ghost">
                        Edit
                      </Button>
                      <Button
                        disabled={role.isSystem}
                        onClick={() => setDeleteTarget(backend)}
                        title={role.isSystem ? 'System roles cannot be deleted' : undefined}
                        type="button"
                        variant="ghost"
                      >
                        Delete
                      </Button>
                    </div>
                  )
                }
                description={role.description}
                title={role.name}
              />
              <div className="grid gap-5 p-5">
                <div className="flex items-center justify-between rounded-md bg-slate-50 px-4 py-3 dark:bg-zinc-800/60">
                  <span className="text-sm text-slate-600 dark:text-zinc-400">Assigned users</span>
                  <span className="text-lg font-semibold text-slate-950 dark:text-zinc-100">{role.users}</span>
                </div>
                <div>
                  <p className="mb-3 text-sm font-semibold text-slate-950 dark:text-zinc-100">Permissions</p>
                  <div className="flex flex-wrap gap-2">
                    {role.permissions.length === 0 ? (
                      <span className="text-xs text-slate-400 dark:text-zinc-500">No permissions granted</span>
                    ) : (
                      role.permissions.map((permission) => (
                        <Badge key={permission} variant="default">
                          {permission}
                        </Badge>
                      ))
                    )}
                  </div>
                </div>
              </div>
            </Card>
          )
        })}
      </section>

      <Modal
        footer={
          <>
            <Button onClick={() => setIsFormOpen(false)} type="button" variant="secondary">
              Cancel
            </Button>
            <Button disabled={isSaving} onClick={handleSubmit} type="button">
              {isSaving ? 'Saving...' : editing ? 'Save changes' : 'Create role'}
            </Button>
          </>
        }
        isOpen={isFormOpen}
        onClose={() => setIsFormOpen(false)}
        size="lg"
        title={editing ? 'Edit role' : 'New role'}
      >
        <div className="grid gap-4">
          <TextInput
            disabled={Boolean(editing)}
            label={editing ? 'Name (cannot be changed)' : 'Name'}
            name="name"
            onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            value={form.name}
          />
          <TextInput
            label="Description"
            name="description"
            onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
            value={form.description}
          />
          <div>
            <p className="mb-2 text-sm font-medium text-slate-700 dark:text-zinc-300">Permissions</p>
            <div className="grid max-h-72 gap-1.5 overflow-y-auto rounded-md border border-slate-200 p-3 dark:border-zinc-800">
              {permissions.map((permission) => (
                <label
                  className="flex cursor-pointer items-center gap-2.5 rounded px-2 py-1.5 text-sm hover:bg-slate-50 dark:hover:bg-zinc-800"
                  key={permission.id}
                >
                  <input
                    checked={form.permissionCodes.includes(permission.code)}
                    className="h-4 w-4 accent-cyan-600 dark:accent-cyan-500"
                    onChange={() => togglePermission(permission.code)}
                    type="checkbox"
                  />
                  <span className="font-mono text-xs text-slate-700 dark:text-zinc-300">{permission.code}</span>
                  <span className="text-xs text-slate-400 dark:text-zinc-500">{permission.description}</span>
                </label>
              ))}
            </div>
          </div>
          {isFormOpen && (
            <TableAccessEditor
              onChange={(connectionId, access) => setTableAccess((t) => ({ ...t, [connectionId]: access }))}
              roleId={editing?.id ?? null}
              value={tableAccess}
            />
          )}
        </div>
      </Modal>

      <Modal
        footer={
          <>
            <Button onClick={() => setDeleteTarget(null)} type="button" variant="secondary">
              Cancel
            </Button>
            <Button onClick={handleDeleteConfirm} type="button" variant="danger">
              Delete
            </Button>
          </>
        }
        isOpen={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title="Delete role"
      >
        This permanently removes "{deleteTarget?.name}". Users holding it lose its permissions immediately.
      </Modal>
    </PageContainer>
  )
}
