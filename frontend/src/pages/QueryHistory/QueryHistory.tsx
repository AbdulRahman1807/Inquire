import React, { useEffect, useMemo, useState } from 'react';
import type { QueryHistoryItem } from '../../types';
import { Card } from '../../components/common/Card';
import { Button } from '../../components/ui/Button';
import { Input } from '../../components/common/Input';
import { Table, type Column } from '../../components/common/Table';
import { QueryStatusBadge, RiskBadge } from '../../components/query/QueryStatusBadge';
import { SearchIcon, CopyIcon, CheckIcon, HistoryIcon } from '../../components/common/Icons';
import { useToast } from '../../components/common/ToastContext';
import { apiClient } from '../../services/api/client';
import { useConnectionsData } from '../../services/api/hooks';
import { extractErrorMessage } from '../../lib/apiErrors';
import { toQueryHistoryItem } from '../../features/queryHistory/adapters';

const PAGE_SIZE = 50;

export const QueryHistory: React.FC = () => {
  const { data: connections } = useConnectionsData();
  const { addToast } = useToast();

  const [history, setHistory] = useState<QueryHistoryItem[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');
  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  // Per-connection row limit, not an offset -- history is merged from many
  // connections into one list, so "load more" widens how deep we fetch on
  // every connection rather than paging a single list.
  const [visibleLimit, setVisibleLimit] = useState(PAGE_SIZE);
  const [hasMore, setHasMore] = useState(false);
  const [totalCount, setTotalCount] = useState(0);
  const [failedConnections, setFailedConnections] = useState<string[]>([]);

  useEffect(() => {
    let cancelled = false;
    const connectionNameById = new Map(connections.map((c) => [c.id, c.name]));

    async function loadHistory() {
      setIsLoading(true);
      setError('');
      try {
        // History is per-connection on the backend -- fan out across every
        // connection this user can see and merge into one list, matching
        // this page's original "everything in one place" design. A
        // connection that fails to load is tracked (not silently dropped)
        // so a partial result is visibly distinguishable from "no history."
        const results = await Promise.all(
          connections.map((c) =>
            apiClient
              .getHistory(c.id, visibleLimit)
              .then((res) => ({
                connectionName: c.name,
                total: res.total,
                items: res.items.map((item) => toQueryHistoryItem(item, connectionNameById)),
                failed: false,
              }))
              .catch(() => ({ connectionName: c.name, total: 0, items: [] as QueryHistoryItem[], failed: true })),
          ),
        );
        if (!cancelled) {
          const merged = results
            .flatMap((r) => r.items)
            .sort((a, b) => (a.executedAt < b.executedAt ? 1 : -1));
          setHistory(merged);
          setHasMore(results.some((r) => r.total > visibleLimit));
          setTotalCount(results.reduce((sum, r) => sum + r.total, 0));
          setFailedConnections(results.filter((r) => r.failed).map((r) => r.connectionName));
        }
      } catch (err) {
        if (!cancelled) setError(extractErrorMessage(err, 'Could not load query history.'));
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    void loadHistory();
    return () => {
      cancelled = true;
    };
  }, [connections, visibleLimit]);

  const filteredHistory = useMemo(
    () =>
      history.filter((item) => {
        const matchesSearch =
          item.sql.toLowerCase().includes(searchTerm.toLowerCase()) ||
          item.connectionName.toLowerCase().includes(searchTerm.toLowerCase());
        const matchesStatus = statusFilter === 'ALL' || item.status === statusFilter;
        return matchesSearch && matchesStatus;
      }),
    [history, searchTerm, statusFilter],
  );

  const handleCopySQL = (sql: string, id: string) => {
    navigator.clipboard.writeText(sql);
    setCopiedId(id);
    addToast('SQL Copied', 'Query statement copied to clipboard', 'success');
    setTimeout(() => setCopiedId(null), 2000);
  };

  const columns: Column<QueryHistoryItem>[] = [
    {
      key: 'sql',
      title: 'Connection / SQL Statement',
      render: (item) => (
        <div className="space-y-1 py-1 max-w-md">
          <span className="font-semibold text-slate-900 text-xs dark:text-zinc-100">{item.connectionName}</span>
          <div className="bg-slate-950 p-2 rounded border border-slate-800 font-mono text-[11px] text-cyan-300 overflow-x-auto whitespace-pre-wrap">
            {item.sql}
          </div>
          {item.errorMessage && (
            <p className="text-[11px] text-rose-600 dark:text-rose-400">{item.errorMessage}</p>
          )}
        </div>
      ),
    },
    {
      key: 'queryType',
      title: 'Type & Risk',
      render: (item) => (
        <div className="space-y-1">
          <span className="px-2 py-0.5 rounded text-xs font-mono bg-slate-100 text-cyan-700 border border-slate-200 dark:bg-zinc-800 dark:text-cyan-400 dark:border-zinc-700">
            {item.queryType}
          </span>
          <div>
            <RiskBadge riskLevel={item.riskLevel} size="sm" />
          </div>
        </div>
      ),
    },
    {
      key: 'status',
      title: 'Status',
      render: (item) => <QueryStatusBadge status={item.status} size="sm" />,
    },
    {
      key: 'metrics',
      title: 'Metrics',
      render: (item) => (
        <div className="text-xs space-y-1">
          <p className="text-slate-800 font-mono font-medium dark:text-zinc-200">{item.durationMs} ms</p>
          <p className="text-slate-500 dark:text-zinc-500">{item.rowsReturned} rows</p>
        </div>
      ),
    },
    {
      key: 'executedAt',
      title: 'Executed At',
      render: (item) => <span className="text-xs text-slate-500 dark:text-zinc-500">{item.executedAt}</span>,
    },
    {
      key: 'actions',
      title: 'Actions',
      align: 'right',
      render: (item) => (
        <button
          onClick={() => handleCopySQL(item.sql, item.id)}
          title="Copy SQL"
          className="p-1.5 text-slate-400 hover:text-cyan-600 hover:bg-slate-200/60 rounded transition cursor-pointer dark:text-zinc-500 dark:hover:text-cyan-400 dark:hover:bg-zinc-800"
        >
          {copiedId === item.id ? <CheckIcon size={15} className="text-emerald-600 dark:text-emerald-400" /> : <CopyIcon size={15} />}
        </button>
      ),
    },
  ];

  return (
    <div className="flex-1 bg-slate-50 text-slate-900 overflow-y-auto p-8 space-y-8 dark:bg-zinc-950 dark:text-zinc-100">
      {/* Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-extrabold text-slate-900 flex items-center space-x-2 tracking-tight dark:text-zinc-100">
            <HistoryIcon size={24} className="text-cyan-600 dark:text-cyan-400" />
            <span>Query History & Execution Logs</span>
          </h2>
          <p className="text-sm text-slate-500 mt-1 dark:text-zinc-500">
            Real execution records across every connection you can access.
          </p>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-500/20 dark:bg-rose-500/10 dark:text-rose-400">
          {error}
        </div>
      )}

      {failedConnections.length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-400">
          Couldn't load history for: {failedConnections.join(', ')}. Results below are incomplete.
        </div>
      )}

      {/* Stats Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Card variant="glass">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Total Executions</p>
          <p className="text-3xl font-extrabold text-slate-900 mt-2 dark:text-zinc-100">{totalCount}</p>
          {hasMore && (
            <p className="text-[11px] text-slate-400 mt-1 dark:text-zinc-600">{history.length} loaded</p>
          )}
        </Card>

        <Card variant="glass">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Successful</p>
          <p className="text-3xl font-extrabold text-emerald-600 mt-2 dark:text-emerald-400">
            {history.filter((h) => h.status === 'completed').length}
          </p>
        </Card>

        <Card variant="glass">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Avg Latency</p>
          <p className="text-3xl font-extrabold text-cyan-600 mt-2 dark:text-cyan-400">
            {Math.round(
              history.reduce((acc, h) => acc + h.durationMs, 0) / Math.max(1, history.length)
            )}{' '}
            ms
          </p>
        </Card>
      </div>

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white p-4 rounded-xl border border-slate-200 shadow-sm dark:bg-zinc-900 dark:border-zinc-800">
        <div className="w-full sm:w-96">
          <Input
            placeholder="Filter by connection or SQL syntax..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            leftIcon={<SearchIcon size={16} />}
          />
        </div>

        <div className="flex items-center space-x-2">
          <span className="text-xs text-slate-500 font-medium dark:text-zinc-500">Status Filter:</span>
          {['ALL', 'completed', 'failed', 'executing'].map((st) => (
            <button
              key={st}
              onClick={() => setStatusFilter(st)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer ${
                statusFilter === st
                  ? 'bg-cyan-600 text-white font-bold shadow-sm dark:bg-cyan-500 dark:text-zinc-950'
                  : 'bg-slate-100 text-slate-600 hover:text-slate-900 hover:bg-slate-200 dark:bg-zinc-800 dark:text-zinc-400 dark:hover:text-zinc-100 dark:hover:bg-zinc-700'
              }`}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      {/* History Table */}
      <Table
        columns={columns}
        data={filteredHistory}
        keyExtractor={(item) => item.id}
        isLoading={isLoading}
        emptyMessage="No query history logs found matching filters"
      />

      {hasMore && (
        <div className="flex justify-center">
          <Button
            variant="secondary"
            size="sm"
            isLoading={isLoading}
            onClick={() => setVisibleLimit((limit) => limit + PAGE_SIZE)}
          >
            Load more
          </Button>
        </div>
      )}
    </div>
  );
};
export default QueryHistory;
