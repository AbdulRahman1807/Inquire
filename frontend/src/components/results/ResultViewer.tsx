import React, { useState, useMemo, useCallback } from 'react';
import type { ExecutionResult } from '../../types';
import { Table, type Column } from '../common/Table';
import { Button } from '../ui/Button';
import { Input } from '../common/Input';
import {
  SearchIcon,
  DownloadIcon,
  CopyIcon,
  CheckIcon,
  TableIcon,
  ClockIcon,
  BarChartIcon,
  LightbulbIcon,
} from '../common/Icons';
import { useToast } from '../common/ToastContext';
import { ChartPanel } from './ChartPanel';
import { InsightsPanel } from './InsightsPanel';

export interface ResultViewerProps {
  result: ExecutionResult;
}

type ResultView = 'table' | 'chart' | 'insights';

const VIEWS: { id: ResultView; label: string; icon: React.FC<{ size?: number }> }[] = [
  { id: 'table', label: 'Table', icon: TableIcon },
  { id: 'chart', label: 'Chart', icon: BarChartIcon },
  { id: 'insights', label: 'Insights', icon: LightbulbIcon },
];

export const ResultViewer: React.FC<ResultViewerProps> = ({ result }) => {
  // Table first, always. The chart is an aid to reading the result, not a
  // replacement for it -- and it is the table that satisfies the relief rule
  // for the two low-contrast palette slots (see features/visualization/palette).
  const [view, setView] = useState<ResultView>('table');
  const [searchTerm, setSearchTerm] = useState('');
  const [sortKey, setSortKey] = useState<string | undefined>(undefined);
  const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('asc');
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(5);
  const [copiedRow, setCopiedRow] = useState<number | null>(null);

  const { addToast } = useToast();

  // Handle Sort Toggle
  const handleSort = (key: string) => {
    if (sortKey === key) {
      if (sortDirection === 'asc') setSortDirection('desc');
      else {
        setSortKey(undefined);
        setSortDirection('asc');
      }
    } else {
      setSortKey(key);
      setSortDirection('asc');
    }
  };

  // Filtered & Sorted Rows
  const filteredRows = useMemo(() => {
    let rows = [...result.rows];

    if (searchTerm.trim()) {
      const q = searchTerm.toLowerCase();
      rows = rows.filter((row) =>
        Object.values(row).some((val) =>
          String(val).toLowerCase().includes(q)
        )
      );
    }

    if (sortKey) {
      rows.sort((a, b) => {
        const valA = a[sortKey];
        const valB = b[sortKey];
        if (valA === valB) return 0;
        if (valA === null || valA === undefined) return 1;
        if (valB === null || valB === undefined) return -1;
        if (typeof valA === 'number' && typeof valB === 'number') {
          return sortDirection === 'asc' ? valA - valB : valB - valA;
        }
        return sortDirection === 'asc'
          ? String(valA).localeCompare(String(valB))
          : String(valB).localeCompare(String(valA));
      });
    }

    return rows;
  }, [result.rows, searchTerm, sortKey, sortDirection]);

  // Paginated Rows
  const totalPages = Math.max(1, Math.ceil(filteredRows.length / pageSize));
  const paginatedRows = useMemo(() => {
    const start = (currentPage - 1) * pageSize;
    return filteredRows.slice(start, start + pageSize);
  }, [filteredRows, currentPage, pageSize]);

  // Handle CSV Export
  const handleExportCSV = () => {
    if (!result.columns.length || !result.rows.length) return;

    const headers = result.columns.join(',');
    const rowLines = result.rows.map((row) =>
      result.columns
        .map((col) => {
          const cell = row[col] ?? '';
          const escaped = String(cell).replace(/"/g, '""');
          return `"${escaped}"`;
        })
        .join(',')
    );

    const csvContent = [headers, ...rowLines].join('\n');
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `query_result_${result.queryId}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);

    addToast('CSV Downloaded', `Exported ${result.rows.length} rows to CSV`, 'success');
  };

  // Handle Copy Row
  const handleCopyRow = useCallback((row: Record<string, unknown>, idx: number) => {
    navigator.clipboard.writeText(JSON.stringify(row, null, 2));
    setCopiedRow(idx);
    addToast('Row Copied', 'Row data copied as JSON to clipboard', 'info');
    setTimeout(() => setCopiedRow(null), 2000);
  }, [addToast]);

  // Build Table Columns dynamically
  const columns: Column<Record<string, unknown>>[] = useMemo(() => {
    const cols: Column<Record<string, unknown>>[] = result.columns.map((colKey) => ({
      key: colKey,
      title: colKey.replace(/_/g, ' '),
      sortable: true,
      render: (row) => {
        const val = row[colKey];
        if (val === null || val === undefined) {
          return <span className="text-slate-400 italic dark:text-zinc-600">null</span>;
        }
        if (typeof val === 'boolean') {
          return (
            <span
              className={`px-2 py-0.5 rounded text-[11px] font-mono border ${
                val
                  ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-400 dark:border-emerald-500/20'
                  : 'bg-slate-100 text-slate-500 border-slate-200 dark:bg-zinc-800 dark:text-zinc-400 dark:border-zinc-700'
              }`}
            >
              {String(val)}
            </span>
          );
        }
        return <span className="font-mono text-slate-700 dark:text-zinc-300">{String(val)}</span>;
      },
    }));

    // Action column to copy row JSON
    cols.push({
      key: '__actions__',
      title: 'Action',
      align: 'center',
      width: '80px',
      render: (row, idx) => (
        <button
          onClick={() => handleCopyRow(row, idx)}
          title="Copy Row JSON"
          className="p-1 rounded text-slate-400 hover:text-cyan-600 hover:bg-slate-100 transition dark:text-zinc-500 dark:hover:text-cyan-400 dark:hover:bg-zinc-800"
        >
          {copiedRow === idx ? <CheckIcon size={14} className="text-emerald-600 dark:text-emerald-400" /> : <CopyIcon size={14} />}
        </button>
      ),
    });

    return cols;
  }, [result.columns, copiedRow, handleCopyRow]);

  return (
    <div className="mt-4 bg-white rounded-xl p-5 border border-slate-200 shadow-md dark:bg-zinc-900 dark:border-zinc-800">
      {/* Metrics Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4 pb-4 mb-4 border-b border-slate-200 dark:border-zinc-800">
        <div className="flex items-center space-x-4">
          <div className="flex items-center space-x-1.5 text-xs text-slate-700 dark:text-zinc-300">
            <TableIcon size={16} className="text-cyan-600 dark:text-cyan-400" />
            <span className="font-bold text-slate-900 dark:text-zinc-100">{result.rows.length}</span>
            <span className="text-slate-500 dark:text-zinc-500">Rows Returned</span>
          </div>

          <div className="flex items-center space-x-1.5 text-xs text-slate-700 border-l border-slate-200 pl-4 dark:text-zinc-300 dark:border-zinc-800">
            <ClockIcon size={16} className="text-emerald-600 dark:text-emerald-400" />
            <span className="font-bold text-emerald-700 dark:text-emerald-400">{result.executionTimeMs} ms</span>
            <span className="text-slate-500 dark:text-zinc-500">Execution Duration</span>
          </div>
        </div>

        <div className="flex items-center space-x-2">
          <Button
            variant="outline"
            size="sm"
            onClick={handleExportCSV}
            leftIcon={<DownloadIcon size={14} />}
          >
            Export CSV
          </Button>
        </div>
      </div>

      {/* View switch */}
      <div
        role="tablist"
        aria-label="Result view"
        className="flex items-center gap-1 mb-4 border-b border-slate-200 dark:border-zinc-800"
      >
        {VIEWS.map(({ id, label, icon: Icon }) => {
          const active = view === id;
          return (
            <button
              key={id}
              role="tab"
              aria-selected={active}
              onClick={() => setView(id)}
              className={`flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 -mb-px transition ${
                active
                  ? 'border-cyan-500 text-cyan-700 dark:text-cyan-400'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:text-zinc-500 dark:hover:text-zinc-200'
              }`}
            >
              <Icon size={14} />
              {label}
            </button>
          );
        })}
      </div>

      {view === 'chart' && <ChartPanel result={result} />}
      {view === 'insights' && (
        <InsightsPanel result={result} truncated={result.rows.length < result.totalCount} />
      )}

      {view === 'table' && (
      <>
      {/* Controls Bar: Search & Pagination Selector */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div className="w-full sm:w-64">
          <Input
            placeholder="Search within results..."
            value={searchTerm}
            onChange={(e) => {
              setSearchTerm(e.target.value);
              setCurrentPage(1);
            }}
            leftIcon={<SearchIcon size={16} />}
          />
        </div>

        <div className="flex items-center space-x-3 text-xs text-slate-500 dark:text-zinc-500">
          <span>Rows per page:</span>
          <select
            value={pageSize}
            onChange={(e) => {
              setPageSize(Number(e.target.value));
              setCurrentPage(1);
            }}
            className="bg-slate-100 border border-slate-300 rounded-lg px-2 py-1 text-slate-800 focus:outline-none focus:border-cyan-500 dark:bg-zinc-800 dark:border-zinc-700 dark:text-zinc-200"
          >
            <option value={5}>5</option>
            <option value={10}>10</option>
            <option value={20}>20</option>
            <option value={50}>50</option>
          </select>
        </div>
      </div>

      {/* Dynamic Data Table */}
      <Table
        columns={columns}
        data={paginatedRows}
        keyExtractor={(_, index) => String(index)}
        onSort={handleSort}
        sortKey={sortKey}
        sortDirection={sortDirection}
        emptyMessage={searchTerm ? 'No matching rows found' : 'Empty query result set'}
      />

      {/* Pagination Footer */}
      <div className="flex items-center justify-between mt-4 pt-3 border-t border-slate-200 text-xs text-slate-500 dark:border-zinc-800 dark:text-zinc-500">
        <div>
          Showing {filteredRows.length > 0 ? (currentPage - 1) * pageSize + 1 : 0} to{' '}
          {Math.min(currentPage * pageSize, filteredRows.length)} of {filteredRows.length} entries
        </div>

        <div className="flex items-center space-x-2">
          <Button
            variant="secondary"
            size="sm"
            disabled={currentPage === 1}
            onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
          >
            Previous
          </Button>

          <span className="px-2 text-slate-700 font-medium dark:text-zinc-300">
            Page {currentPage} of {totalPages}
          </span>

          <Button
            variant="secondary"
            size="sm"
            disabled={currentPage >= totalPages}
            onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
          >
            Next
          </Button>
        </div>
      </div>
      </>
      )}
    </div>
  );
};
