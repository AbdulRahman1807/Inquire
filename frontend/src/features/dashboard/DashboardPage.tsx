import { useEffect, useMemo, useState } from 'react'
import { Activity, Cable, Database, Users as UsersIcon } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Card, CardHeader } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { PageContainer } from '../../components/layout/PageContainer'
import { PageHeader } from '../../components/ui/PageHeader'
import { Skeleton } from '../../components/ui/Skeleton'
import { StatusNotice } from '../../components/ui/StatusNotice'
import { connectionStatusVariant, toDatabaseConnection } from '../connections/adapters'
import { toAuditLog } from '../audit/adapters'
import { apiClient } from '../../services/api/client'
import { useAuditLogData, useConnectionsData, useUsersData } from '../../services/api/hooks'

export function DashboardPage() {
  const { data: connectionsRaw, error: connectionsError, isLoading: connectionsLoading } = useConnectionsData()
  const { data: users, error: usersError, isLoading: usersLoading } = useUsersData()
  const { data: auditLogsRaw, error: auditLogsError, isLoading: auditLogsLoading } = useAuditLogData()

  const [schemaObjectCount, setSchemaObjectCount] = useState<number | null>(null);
  const [unreachableConnectionCount, setUnreachableConnectionCount] = useState(0);

  useEffect(() => {
    let cancelled = false;

    async function countTables() {
      const results = await Promise.allSettled(
        connectionsRaw.map((c) => apiClient.getConnectionTables(c.id).then((tables) => tables.length)),
      );
      if (cancelled) return;
      const counts = results.map((r) => (r.status === 'fulfilled' ? r.value : 0));
      const failures = results.filter((r) => r.status === 'rejected').length;
      setSchemaObjectCount(counts.reduce((a, b) => a + b, 0));
      setUnreachableConnectionCount(failures);
    }

    void countTables();
    return () => {
      cancelled = true;
    };
  }, [connectionsRaw]);

  const ownerNameById = useMemo(() => new Map(users.map((u) => [u.id, u.full_name])), [users]);
  const connections = connectionsRaw.map((c) => toDatabaseConnection(c, ownerNameById));
  const actorNameById = ownerNameById;
  const recentAuditLogs = auditLogsRaw.items.slice(0, 5).map((log) => toAuditLog(log, actorNameById));

  // Each metric's data comes from a separately-loaded resource -- surface
  // every failure, not just the connections one, so a page that looks
  // "empty" (e.g. 0 registered users) is distinguishable from a page where
  // that specific fetch actually failed.
  const combinedError = [connectionsError, usersError, auditLogsError].filter(Boolean).join(' ')
  const combinedIsLoading = connectionsLoading || usersLoading || auditLogsLoading

  const metrics = [
    { label: 'Active connections', value: String(connectionsRaw.length), icon: Cable, caption: null as string | null },
    { label: 'Registered users', value: String(users.length), icon: UsersIcon, caption: null },
    {
      label: 'Schema objects',
      value: schemaObjectCount === null ? '…' : String(schemaObjectCount),
      icon: Database,
      caption:
        unreachableConnectionCount > 0
          ? `${unreachableConnectionCount} connection${unreachableConnectionCount === 1 ? '' : 's'} unreachable`
          : null,
    },
    { label: 'Audit events', value: String(auditLogsRaw.total), icon: Activity, caption: null },
  ];

  return (
    <PageContainer>
      <PageHeader
        description="A single operational view for platform health, connections, and recent activity."
        title="Dashboard"
      />
      <StatusNotice error={combinedError} />
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {metrics.map((metric) => (
          <Card className="p-5" key={metric.label}>
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="text-sm text-slate-500 dark:text-zinc-400">{metric.label}</p>
                {combinedIsLoading ? (
                  <Skeleton className="mt-2 h-8 w-16" />
                ) : (
                  <p className="mt-2 text-3xl font-semibold text-slate-950 dark:text-zinc-100">{metric.value}</p>
                )}
                {metric.caption ? (
                  <p className="mt-1 text-xs text-amber-600 dark:text-amber-400">{metric.caption}</p>
                ) : null}
              </div>
              <div className="grid h-10 w-10 place-items-center rounded-md bg-cyan-50 text-cyan-800 dark:bg-cyan-500/10 dark:text-cyan-400">
                <metric.icon aria-hidden="true" size={20} />
              </div>
            </div>
          </Card>
        ))}
      </section>
      <section className="grid gap-6 xl:grid-cols-[1.15fr_0.85fr]">
        <Card>
          <CardHeader
            description="Live status across every registered database connection."
            title="Connection Health"
          />
          <DataTable headers={['Connection', 'Engine', 'Status', 'Last sync']} isLoading={connectionsLoading}>
            {connections.map((connection) => (
              <tr key={connection.id}>
                <td className="px-5 py-4 font-medium text-slate-950 dark:text-zinc-100">{connection.name}</td>
                <td className="px-5 py-4 text-slate-600 dark:text-zinc-400">{connection.engine}</td>
                <td className="px-5 py-4">
                  <Badge variant={connectionStatusVariant(connection.status)}>{connection.status}</Badge>
                </td>
                <td className="px-5 py-4 text-slate-600 dark:text-zinc-400">{connection.lastSync}</td>
              </tr>
            ))}
          </DataTable>
        </Card>
        <Card>
          <CardHeader description="Most recent pipeline events." title="Recent Audit" />
          <div className="grid gap-3 p-5">
            {recentAuditLogs.length === 0 ? (
              <p className="text-sm text-slate-400 dark:text-zinc-500">No audit events yet.</p>
            ) : (
              recentAuditLogs.map((log) => (
                <div className="rounded-md border border-slate-200 p-4 dark:border-zinc-800" key={log.id}>
                  <div className="flex items-start justify-between gap-3">
                    <p className="font-mono text-xs font-medium text-slate-950 dark:text-zinc-100">{log.eventType}</p>
                  </div>
                  <p className="mt-1 text-sm text-slate-600 dark:text-zinc-400">{log.actorLabel}</p>
                  <p className="mt-3 text-xs text-slate-500 dark:text-zinc-500">{log.createdAt}</p>
                </div>
              ))
            )}
          </div>
        </Card>
      </section>
    </PageContainer>
  )
}
