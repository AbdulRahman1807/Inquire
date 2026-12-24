import { useEffect, useState } from 'react'
import { RefreshCw, Search } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card, CardHeader } from '../../components/ui/Card'
import { PageContainer } from '../../components/layout/PageContainer'
import { PageHeader } from '../../components/ui/PageHeader'
import { StatusNotice } from '../../components/ui/StatusNotice'
import { TextInput } from '../../components/ui/TextInput'
import { useToast } from '../../components/common/ToastContext'
import { apiClient } from '../../services/api/client'
import { useConnectionsData } from '../../services/api/hooks'
import { extractErrorMessage } from '../../lib/apiErrors'
import type { SchemaNote, SchemaNotes } from '../../types/moduleA'
import { useAuth } from '../auth/useAuth'
import { toSchemaTable } from './adapters'
import { NoteField } from './NoteField'
import { TermsCard } from './TermsCard'

const NO_NOTES: SchemaNotes = { can_edit: false, notes: [] }

export function SchemaExplorerPage() {
  const { data: connections } = useConnectionsData()
  const { addToast } = useToast()
  const { hasPermission } = useAuth()

  const [manualConnectionId, setManualConnectionId] = useState('')
  const [tables, setTables] = useState<ReturnType<typeof toSchemaTable>[]>([])
  const [notes, setNotes] = useState<SchemaNotes>(NO_NOTES)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [searchTerm, setSearchTerm] = useState('')
  const [isRefreshing, setIsRefreshing] = useState(false)

  // Derived rather than seeded via an effect -- defaults to the first
  // connection until the user picks one explicitly.
  const selectedConnectionId = manualConnectionId || connections[0]?.id || ''

  useEffect(() => {
    if (!selectedConnectionId) return
    let cancelled = false

    async function loadTables() {
      setIsLoading(true)
      setError('')
      // Until this connection's tables are here, the ones on screen belong to
      // the last one, and must not be edited.
      setNotes(NO_NOTES)
      try {
        const [backendTables, savedNotes] = await Promise.all([
          apiClient.getConnectionTables(selectedConnectionId),
          apiClient.getSchemaNotes(selectedConnectionId),
        ])
        if (!cancelled) {
          setNotes(savedNotes)
          setTables(backendTables.map((t) => toSchemaTable(t, selectedConnectionId)))
        }
      } catch (err) {
        if (!cancelled) setError(extractErrorMessage(err, 'Could not load schema.'))
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }

    void loadTables()

    return () => {
      cancelled = true
    }
  }, [selectedConnectionId])

  const handleRefresh = async () => {
    if (!selectedConnectionId) return
    setIsRefreshing(true)
    try {
      await apiClient.refreshSchema(selectedConnectionId)
      const [backendTables, savedNotes] = await Promise.all([
        apiClient.getConnectionTables(selectedConnectionId),
        apiClient.getSchemaNotes(selectedConnectionId),
      ])
      setNotes(savedNotes)
      setTables(backendTables.map((t) => toSchemaTable(t, selectedConnectionId)))
      addToast('Schema refreshed', '', 'success')
    } catch (err) {
      addToast('Refresh failed', extractErrorMessage(err, 'Could not refresh schema.'), 'error')
    } finally {
      setIsRefreshing(false)
    }
  }

  const canEdit = notes.can_edit && hasPermission('connections:write')

  const saveNote = async (subject: Partial<SchemaNote>, note: string) => {
    try {
      await apiClient.saveSchemaNote(selectedConnectionId, {
        schema_name: '',
        table_name: '',
        column_name: '',
        term: '',
        ...subject,
        note,
      })
      setNotes(await apiClient.getSchemaNotes(selectedConnectionId))
      return true
    } catch (err) {
      addToast('Note not saved', extractErrorMessage(err, 'Could not save the note.'), 'error')
      return false
    }
  }

  const noteOn = (schema: string, table: string, column = '') =>
    notes.notes.find(
      (n) => n.schema_name === schema && n.table_name === table && n.column_name === column,
    )?.note ?? ''

  const query = searchTerm.trim().toLowerCase()
  const filteredTables = query
    ? tables.filter(
        (table) =>
          table.name.toLowerCase().includes(query) ||
          table.schema.toLowerCase().includes(query) ||
          table.columns.some((c) => c.name.toLowerCase().includes(query)),
      )
    : tables

  return (
    <PageContainer>
      <PageHeader
        description="Browse database schemas and inspect table columns before granting access or composing governed queries."
        title="Schema Explorer"
      />
      <div className="flex flex-wrap items-center gap-3">
        <label className="grid gap-2 text-sm font-medium text-slate-700 dark:text-zinc-300">
          Connection
          <select
            className="h-11 min-w-64 rounded-md border border-slate-300 bg-white px-3 text-slate-950 outline-none focus:border-cyan-700 focus:ring-4 focus:ring-cyan-100 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:focus:border-cyan-500 dark:focus:ring-cyan-500/20"
            disabled={isRefreshing}
            onChange={(e) => setManualConnectionId(e.target.value)}
            value={selectedConnectionId}
          >
            {connections.length === 0 && <option value="">No connections yet</option>}
            {connections.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <Button
          disabled={!selectedConnectionId || isRefreshing}
          onClick={handleRefresh}
          type="button"
          variant="secondary"
          leftIcon={<RefreshCw aria-hidden="true" size={16} />}
        >
          {isRefreshing ? 'Refreshing...' : 'Refresh schema'}
        </Button>
      </div>
      <StatusNotice error={error} isLoading={isLoading} />
      <div className="flex items-center gap-3 rounded-lg border border-slate-200 bg-white p-3 shadow-sm dark:border-zinc-800 dark:bg-zinc-900">
        <Search aria-hidden="true" className="ml-2 text-slate-400 dark:text-zinc-500" size={18} />
        <TextInput
          aria-label="Search schema"
          className="border-0 focus:ring-0"
          label=""
          name="schema-search"
          onChange={(e) => setSearchTerm(e.target.value)}
          placeholder="Search schemas, tables, or columns"
          type="search"
          value={searchTerm}
        />
      </div>
      {tables.length > 0 && (
        <TermsCard
          canEdit={canEdit}
          key={selectedConnectionId}
          onSave={(term, note) => saveNote({ term }, note)}
          terms={notes.notes.filter((n) => n.term)}
        />
      )}
      {canEdit && tables.length > 0 && (
        <p className="text-sm text-slate-600 dark:text-zinc-400">
          Notes help the AI understand your tables. They are sent to your AI provider with questions, so don't put
          passwords or private data in them.
        </p>
      )}
      <section className="grid gap-5">
        {filteredTables.map((table) => (
          <Card key={table.id}>
            <CardHeader description={`${table.schema}.${table.name}`} title={table.name} />
            {(canEdit || noteOn(table.schema, table.name)) && (
              <div className="px-5 pt-5">
                <NoteField
                  canEdit={canEdit}
                  note={noteOn(table.schema, table.name)}
                  onSave={(note) => saveNote({ schema_name: table.schema, table_name: table.name }, note)}
                  subject={table.name}
                />
              </div>
            )}
            <div className="grid gap-3 p-5 md:grid-cols-2 xl:grid-cols-4">
              {table.columns.map((column) => (
                <div
                  className="rounded-md border border-slate-200 bg-slate-50 p-4 dark:border-zinc-800 dark:bg-zinc-800/60"
                  key={column.name}
                >
                  <div className="flex items-start justify-between gap-3">
                    <p className="font-mono text-sm font-semibold text-slate-950 dark:text-zinc-100">{column.name}</p>
                    {column.key ? <Badge variant="default">{column.key}</Badge> : null}
                  </div>
                  <p className="mt-2 text-sm text-slate-600 dark:text-zinc-400">{column.type}</p>
                  <p className="mt-3 text-xs uppercase tracking-wide text-slate-500 dark:text-zinc-500">
                    {column.nullable ? 'Nullable' : 'Required'}
                  </p>
                  <div className="mt-3">
                    <NoteField
                      canEdit={canEdit}
                      note={noteOn(table.schema, table.name, column.name)}
                      onSave={(note) =>
                        saveNote({ schema_name: table.schema, table_name: table.name, column_name: column.name }, note)
                      }
                      subject={`${table.name}.${column.name}`}
                    />
                  </div>
                </div>
              ))}
            </div>
          </Card>
        ))}
      </section>
    </PageContainer>
  )
}
