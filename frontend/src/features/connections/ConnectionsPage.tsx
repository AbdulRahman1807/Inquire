import { useMemo, useState } from 'react'
import { Plus, RefreshCw } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card, CardHeader } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { PageContainer } from '../../components/layout/PageContainer'
import { PageHeader } from '../../components/ui/PageHeader'
import { StatusNotice } from '../../components/ui/StatusNotice'
import { TextInput } from '../../components/ui/TextInput'
import { Modal } from '../../components/common/Modal'
import { useToast } from '../../components/common/ToastContext'
import { apiClient } from '../../services/api/client'
import { useConnectionsData, useUsersData } from '../../services/api/hooks'
import { extractErrorMessage } from '../../lib/apiErrors'
import type { BackendDatabaseConnection, BackendDatabaseDialect, ConnectionFormInput } from '../../types/moduleA'
import { connectionStatusVariant, dialectLabel, toDatabaseConnection } from './adapters'

const DIALECTS: BackendDatabaseDialect[] = ['postgresql', 'mysql', 'mssql', 'oracle']

const EMPTY_FORM: ConnectionFormInput = {
  name: '',
  dialect: 'postgresql',
  host: '',
  port: 5432,
  database: '',
  username: '',
  password: '',
  ssl_mode: '',
}

export function ConnectionsPage() {
  const { data: connections, error, isLoading, refetch } = useConnectionsData()
  const { data: users } = useUsersData()
  const { addToast } = useToast()

  const [isFormOpen, setIsFormOpen] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [form, setForm] = useState<ConnectionFormInput>(EMPTY_FORM)
  const [isSaving, setIsSaving] = useState(false)
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null)
  const [isSyncing, setIsSyncing] = useState(false)

  const ownerNameById = useMemo(
    () => new Map(users.map((u) => [u.id, u.full_name])),
    [users],
  )
  const rows = useMemo(
    () => connections.map((c) => ({ backend: c, display: toDatabaseConnection(c, ownerNameById) })),
    [connections, ownerNameById],
  )

  const openCreate = () => {
    setEditingId(null)
    setForm(EMPTY_FORM)
    setIsFormOpen(true)
  }

  const openEdit = (connection: BackendDatabaseConnection) => {
    setEditingId(connection.id)
    setForm({
      name: connection.name,
      dialect: connection.dialect,
      host: connection.host,
      port: connection.port,
      database: connection.database,
      username: connection.username,
      password: '',
      ssl_mode: connection.ssl_mode ?? '',
    })
    setIsFormOpen(true)
  }

  const handleSubmit = async () => {
    setIsSaving(true)
    try {
      if (editingId) {
        await apiClient.updateConnection(editingId, {
          name: form.name,
          host: form.host,
          port: form.port,
          database: form.database,
          username: form.username,
          ssl_mode: form.ssl_mode,
          ...(form.password ? { password: form.password } : {}),
        })
        addToast('Connection updated', form.name, 'success')
      } else {
        await apiClient.createConnection(form)
        addToast('Connection created', form.name, 'success')
      }
      setIsFormOpen(false)
      refetch()
    } catch (err) {
      addToast('Save failed', extractErrorMessage(err, 'Could not save this connection.'), 'error')
    } finally {
      setIsSaving(false)
    }
  }

  const handleTest = async (connection: BackendDatabaseConnection) => {
    try {
      const result = await apiClient.testConnection(connection.id)
      addToast(
        result.success ? 'Connection OK' : 'Connection failed',
        result.message,
        result.success ? 'success' : 'error',
      )
      refetch()
    } catch (err) {
      addToast('Test failed', extractErrorMessage(err, 'Could not test this connection.'), 'error')
    }
  }

  const handleDeleteConfirm = async () => {
    if (!deleteTargetId) return
    try {
      await apiClient.deleteConnection(deleteTargetId)
      addToast('Connection deleted', '', 'info')
      setDeleteTargetId(null)
      refetch()
    } catch (err) {
      addToast('Delete failed', extractErrorMessage(err, 'Could not delete this connection.'), 'error')
    }
  }

  const handleSyncAll = async () => {
    setIsSyncing(true)
    let succeeded = 0
    for (const connection of connections) {
      try {
        await apiClient.refreshConnectionSchema(connection.id)
        succeeded += 1
      } catch {
        // Reported in aggregate below -- one connection's failed refresh
        // shouldn't stop the rest from being attempted.
      }
    }
    addToast('Sync complete', `Refreshed ${succeeded} of ${connections.length} connections`, 'info')
    setIsSyncing(false)
    refetch()
  }

  return (
    <PageContainer>
      <PageHeader
        action={
          <Button onClick={openCreate} type="button" leftIcon={<Plus aria-hidden="true" size={16} />}>
            New connection
          </Button>
        }
        description="Create, monitor, and rotate credentials for database connections available to the Inquire platform."
        title="Database Connections"
      />
      <StatusNotice error={error} />
      <Card>
        <CardHeader
          action={
            <Button
              disabled={isSyncing || connections.length === 0}
              onClick={handleSyncAll}
              type="button"
              variant="secondary"
              leftIcon={<RefreshCw aria-hidden="true" size={16} />}
            >
              {isSyncing ? 'Syncing...' : 'Sync all'}
            </Button>
          }
          description="Live connection inventory from the Inquire backend."
          title="Connections"
        />
        <DataTable headers={['Name', 'Engine', 'Host', 'Owner', 'Status', 'Last sync', 'Actions']} isLoading={isLoading}>
          {rows.map(({ backend, display }) => (
            <tr key={display.id}>
              <td className="px-5 py-4 font-medium text-slate-950 dark:text-zinc-100">{display.name}</td>
              <td className="px-5 py-4 text-slate-600 dark:text-zinc-400">{display.engine}</td>
              <td className="px-5 py-4 font-mono text-xs text-slate-600 dark:text-zinc-400">{display.host}</td>
              <td className="px-5 py-4 text-slate-600 dark:text-zinc-400">{display.owner}</td>
              <td className="px-5 py-4">
                <Badge variant={connectionStatusVariant(display.status)}>{display.status}</Badge>
              </td>
              <td className="px-5 py-4 text-slate-600 dark:text-zinc-400">{display.lastSync}</td>
              <td className="px-5 py-4">
                <div className="flex items-center gap-2">
                  <Button onClick={() => handleTest(backend)} size="sm" type="button" variant="ghost">
                    Test
                  </Button>
                  <Button onClick={() => openEdit(backend)} size="sm" type="button" variant="ghost">
                    Edit
                  </Button>
                  <Button
                    onClick={() => setDeleteTargetId(backend.id)}
                    size="sm"
                    type="button"
                    variant="ghost"
                    className="text-rose-600 hover:bg-rose-50 dark:text-rose-400 dark:hover:bg-rose-500/10"
                  >
                    Delete
                  </Button>
                </div>
              </td>
            </tr>
          ))}
        </DataTable>
      </Card>

      <Modal
        footer={
          <>
            <Button onClick={() => setIsFormOpen(false)} type="button" variant="secondary">
              Cancel
            </Button>
            <Button disabled={isSaving} onClick={handleSubmit} type="button">
              {isSaving ? 'Saving...' : editingId ? 'Save changes' : 'Create connection'}
            </Button>
          </>
        }
        isOpen={isFormOpen}
        onClose={() => setIsFormOpen(false)}
        size="lg"
        title={editingId ? 'Edit connection' : 'New connection'}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <TextInput
            label="Name"
            name="name"
            onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            value={form.name}
          />
          <label className="grid gap-2 text-sm font-medium text-slate-700 dark:text-zinc-300">
            Dialect
            <select
              className="h-11 rounded-md border border-slate-300 bg-white px-3 text-slate-950 outline-none focus:border-cyan-700 focus:ring-4 focus:ring-cyan-100 disabled:bg-slate-100 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:focus:border-cyan-500 dark:focus:ring-cyan-500/20 dark:disabled:bg-zinc-800"
              disabled={Boolean(editingId)}
              onChange={(e) => setForm((f) => ({ ...f, dialect: e.target.value as typeof f.dialect }))}
              value={form.dialect}
            >
              {DIALECTS.map((d) => (
                <option key={d} value={d}>
                  {dialectLabel(d)}
                </option>
              ))}
            </select>
          </label>
          <TextInput
            label="Host"
            name="host"
            onChange={(e) => setForm((f) => ({ ...f, host: e.target.value }))}
            value={form.host}
          />
          <TextInput
            label="Port"
            name="port"
            onChange={(e) => setForm((f) => ({ ...f, port: Number(e.target.value) }))}
            type="number"
            value={form.port}
          />
          <TextInput
            label="Database"
            name="database"
            onChange={(e) => setForm((f) => ({ ...f, database: e.target.value }))}
            value={form.database}
          />
          <TextInput
            label="Username"
            name="username"
            onChange={(e) => setForm((f) => ({ ...f, username: e.target.value }))}
            value={form.username}
          />
          <TextInput
            label={editingId ? 'Password (leave blank to keep current)' : 'Password'}
            name="password"
            onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
            type="password"
            value={form.password}
          />
          <TextInput
            label="SSL mode (optional)"
            name="ssl_mode"
            onChange={(e) => setForm((f) => ({ ...f, ssl_mode: e.target.value }))}
            value={form.ssl_mode ?? ''}
          />
        </div>
      </Modal>

      <Modal
        footer={
          <>
            <Button onClick={() => setDeleteTargetId(null)} type="button" variant="secondary">
              Cancel
            </Button>
            <Button onClick={handleDeleteConfirm} type="button" variant="danger">
              Delete
            </Button>
          </>
        }
        isOpen={Boolean(deleteTargetId)}
        onClose={() => setDeleteTargetId(null)}
        title="Delete connection"
      >
        This permanently removes the connection and its stored credentials. This cannot be undone.
      </Modal>
    </PageContainer>
  )
}
