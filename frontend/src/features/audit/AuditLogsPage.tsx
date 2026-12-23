import { useMemo, useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardHeader } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { PageContainer } from '../../components/layout/PageContainer'
import { PageHeader } from '../../components/ui/PageHeader'
import { StatusNotice } from '../../components/ui/StatusNotice'
import { useAuditLogData, useUsersData } from '../../services/api/hooks'
import { toAuditLog } from './adapters'

const PAGE_SIZE = 50

export function AuditLogsPage() {
  const [offset, setOffset] = useState(0)
  const { data: auditLogsRaw, error, isLoading } = useAuditLogData(PAGE_SIZE, offset)
  const { data: users } = useUsersData()

  const actorNameById = useMemo(() => new Map(users.map((u) => [u.id, u.full_name])), [users])
  const auditLogs = auditLogsRaw.items.map((log) => toAuditLog(log, actorNameById))

  const rangeStart = auditLogsRaw.total === 0 ? 0 : offset + 1
  const rangeEnd = Math.min(offset + PAGE_SIZE, auditLogsRaw.total)
  const canGoPrevious = offset > 0
  const canGoNext = offset + PAGE_SIZE < auditLogsRaw.total

  return (
    <PageContainer>
      <PageHeader
        description="Every recorded step of the chat-to-execution pipeline: generation, validation, confirmation, and execution."
        title="Audit Logs"
      />
      <StatusNotice error={error} />
      <Card>
        <CardHeader
          description={`Showing ${rangeStart}–${rangeEnd} of ${auditLogsRaw.total} events, most recent first.`}
          title="Activity"
        />
        <DataTable headers={['Time', 'Actor', 'Event', 'Resource', 'Details']} isLoading={isLoading}>
          {auditLogs.map((log) => (
            <tr key={log.id}>
              <td className="px-5 py-4 text-slate-600 whitespace-nowrap dark:text-zinc-400">{log.createdAt}</td>
              <td className="px-5 py-4 font-medium text-slate-950 dark:text-zinc-100">{log.actorLabel}</td>
              <td className="px-5 py-4">
                <span className="font-mono text-xs text-slate-700 dark:text-zinc-300">{log.eventType}</span>
              </td>
              <td className="px-5 py-4 font-mono text-xs text-slate-500 dark:text-zinc-500">
                {log.resourceId ? `${log.resourceId.slice(0, 8)}…` : '—'}
              </td>
              <td className="px-5 py-4 font-mono text-xs text-slate-500 min-w-80 whitespace-normal [overflow-wrap:anywhere] dark:text-zinc-500">
                {Object.keys(log.metadata).length > 0 ? JSON.stringify(log.metadata) : '—'}
              </td>
            </tr>
          ))}
        </DataTable>
        <div className="flex items-center justify-between border-t border-slate-200 px-5 py-3 dark:border-zinc-800">
          <span className="text-xs text-slate-500 dark:text-zinc-500">
            Page {Math.floor(offset / PAGE_SIZE) + 1} of {Math.max(1, Math.ceil(auditLogsRaw.total / PAGE_SIZE))}
          </span>
          <div className="flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={!canGoPrevious}
              onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
            >
              Previous
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={!canGoNext}
              onClick={() => setOffset((o) => o + PAGE_SIZE)}
            >
              Next
            </Button>
          </div>
        </div>
      </Card>
    </PageContainer>
  )
}
