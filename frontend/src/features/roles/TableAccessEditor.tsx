import { useEffect, useState } from 'react'
import { extractErrorMessage } from '../../lib/apiErrors'
import { apiClient } from '../../services/api/client'
import { useConnectionsData } from '../../services/api/hooks'
import type { TableAccess, TableName } from '../../types/moduleA'

/** Access per connection id. Only connections the admin opened are present. */
export type TableAccessByConnection = Record<string, TableAccess>

const tableKey = (table: TableName) => `${table.schema_name}.${table.table_name}`

type TableAccessEditorProps = {
  /** Null while the role is still being created. */
  roleId: string | null
  value: TableAccessByConnection
  onChange: (connectionId: string, access: TableAccess) => void
}

export function TableAccessEditor({ roleId, value, onChange }: TableAccessEditorProps) {
  const { data: connections } = useConnectionsData()
  const [selectedId, setSelectedId] = useState('')
  const [loaded, setLoaded] = useState<{ connectionId: string; tables: TableName[]; saved: TableAccess } | null>(null)
  const [error, setError] = useState('')

  const connectionId = selectedId || connections[0]?.id || ''

  useEffect(() => {
    if (!connectionId) return
    let isMounted = true

    async function load() {
      setError('')
      try {
        const [tables, saved] = await Promise.all([
          apiClient.getConnectionTables(connectionId),
          roleId
            ? apiClient.getTableAccess(roleId, connectionId)
            : Promise.resolve<TableAccess>({ all_tables: false, tables: [] }),
        ])
        if (!isMounted) return
        const names = tables.map((t) => ({ schema_name: t.schema_name, table_name: t.name }))
        const known = new Set(names.map(tableKey))
        // Granted views and since-dropped tables aren't in the table list.
        // Showing them keeps saving from silently removing them.
        const extra = saved.tables.filter((t) => !known.has(tableKey(t)))
        setLoaded({ connectionId, tables: [...names, ...extra], saved })
      } catch (err) {
        if (isMounted) setError(extractErrorMessage(err, 'Could not load the tables.'))
      }
    }

    void load()
    return () => {
      isMounted = false
    }
  }, [connectionId, roleId])

  if (connections.length === 0) return null

  const isReady = loaded?.connectionId === connectionId
  const access = isReady ? (value[connectionId] ?? loaded.saved) : null
  const granted = new Set(access?.tables.map(tableKey))

  const toggleTable = (table: TableName) => {
    if (!access) return
    onChange(connectionId, {
      all_tables: false,
      tables: granted.has(tableKey(table))
        ? access.tables.filter((t) => tableKey(t) !== tableKey(table))
        : [...access.tables, table],
    })
  }

  return (
    <div>
      <p className="mb-2 text-sm font-medium text-slate-700 dark:text-zinc-300">Table access</p>
      <select
        aria-label="Database"
        className="mb-2 h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm dark:border-zinc-800 dark:bg-zinc-900"
        onChange={(e) => setSelectedId(e.target.value)}
        value={connectionId}
      >
        {connections.map((connection) => (
          <option key={connection.id} value={connection.id}>
            {connection.name}
          </option>
        ))}
      </select>
      {error && <p className="text-xs text-red-600 dark:text-red-400">{error}</p>}
      {isReady && access && !error && (
        <div className="grid max-h-60 gap-1.5 overflow-y-auto rounded-md border border-slate-200 p-3 dark:border-zinc-800">
          <label className="flex cursor-pointer items-center gap-2.5 rounded px-2 py-1.5 text-sm hover:bg-slate-50 dark:hover:bg-zinc-800">
            <input
              checked={access.all_tables}
              className="h-4 w-4 accent-cyan-600 dark:accent-cyan-500"
              onChange={() => onChange(connectionId, { all_tables: !access.all_tables, tables: [] })}
              type="checkbox"
            />
            <span className="text-slate-700 dark:text-zinc-300">All tables, including ones added later</span>
          </label>
          {loaded.tables.map((table) => (
            <label
              className="flex cursor-pointer items-center gap-2.5 rounded px-2 py-1.5 text-sm hover:bg-slate-50 dark:hover:bg-zinc-800"
              key={tableKey(table)}
            >
              <input
                checked={access.all_tables || granted.has(tableKey(table))}
                className="h-4 w-4 accent-cyan-600 dark:accent-cyan-500"
                disabled={access.all_tables}
                onChange={() => toggleTable(table)}
                type="checkbox"
              />
              <span className="font-mono text-xs text-slate-700 dark:text-zinc-300">{tableKey(table)}</span>
            </label>
          ))}
        </div>
      )}
    </div>
  )
}
