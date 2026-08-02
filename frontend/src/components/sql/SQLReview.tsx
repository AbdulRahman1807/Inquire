import React, { useState } from 'react';
import type { SQLReviewData, QueryStatus } from '../../types';
import { RiskBadge } from '../query/QueryStatusBadge';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { CopyIcon, CheckIcon, ShieldAlertIcon, ShieldCheckIcon, CodeIcon, PlayIcon } from '../common/Icons';
import { useToast } from '../common/ToastContext';

export interface SQLReviewProps {
  data: SQLReviewData;
  status: QueryStatus;
  onExecute: () => void;
}

export const SQLReview: React.FC<SQLReviewProps> = ({ data, status, onExecute }) => {
  const [copied, setCopied] = useState(false);
  const { addToast } = useToast();

  const handleCopy = () => {
    navigator.clipboard.writeText(data.sql);
    setCopied(true);
    addToast('Copied to clipboard', 'SQL query copied to clipboard', 'success');
    setTimeout(() => setCopied(false), 2000);
  };

  const isDangerous = data.riskLevel === 'HIGH' || data.riskLevel === 'CRITICAL' || data.queryType === 'UPDATE' || data.queryType === 'DELETE' || data.queryType === 'DDL';

  return (
    <div className="mt-4 bg-white rounded-xl p-5 border border-slate-200 shadow-md dark:bg-zinc-900 dark:border-zinc-800">
      {/* Header */}
      <div className="flex items-center justify-between pb-3 mb-4 border-b border-slate-200 dark:border-zinc-800">
        <div className="flex items-center space-x-2">
          <CodeIcon className="text-cyan-600 dark:text-cyan-400" size={18} />
          <h4 className="text-sm font-semibold text-slate-800 uppercase tracking-wider dark:text-zinc-200">
            SQL Review Panel
          </h4>
        </div>
        <button
          onClick={handleCopy}
          className="inline-flex items-center space-x-1.5 text-xs text-slate-600 hover:text-cyan-600 transition bg-slate-100 px-3 py-1.5 rounded-lg border border-slate-200 cursor-pointer dark:text-zinc-400 dark:hover:text-cyan-400 dark:bg-zinc-800 dark:border-zinc-700"
        >
          {copied ? <CheckIcon size={14} className="text-emerald-600 dark:text-emerald-400" /> : <CopyIcon size={14} />}
          <span>{copied ? 'Copied' : 'Copy SQL'}</span>
        </button>
      </div>

      {/* Code Viewer */}
      <div className="relative group rounded-lg overflow-hidden border border-slate-800 bg-slate-900 shadow-inner">
        <pre className="p-4 text-sm font-mono text-cyan-300 overflow-x-auto leading-relaxed bg-slate-950">
          <code>{data.sql}</code>
        </pre>
      </div>

      {/* Explanation */}
      <div className="mt-4 bg-slate-50 rounded-lg p-3.5 border border-slate-200 dark:bg-zinc-800/60 dark:border-zinc-800">
        <h5 className="text-xs font-semibold text-slate-500 mb-1 dark:text-zinc-500">AI Explanation</h5>
        <p className="text-xs text-slate-700 leading-relaxed dark:text-zinc-300">{data.explanation}</p>
      </div>

      {/* Metadata Grid */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-4">
        <div className="bg-slate-50/80 rounded-lg p-3 border border-slate-200 dark:bg-zinc-800/40 dark:border-zinc-800">
          <p className="text-[11px] font-bold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Query Type</p>
          <div className="mt-1">
            <Badge
              variant={
                data.queryType === 'SELECT'
                  ? 'cyan'
                  : data.queryType === 'INSERT'
                    ? 'emerald'
                    : data.queryType === 'DDL'
                      ? 'rose'
                      : 'amber'
              }
            >
              {data.queryType}
            </Badge>
          </div>
        </div>

        <div className="bg-slate-50/80 rounded-lg p-3 border border-slate-200 dark:bg-zinc-800/40 dark:border-zinc-800">
          <p className="text-[11px] font-bold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Risk Level</p>
          <div className="mt-1">
            <RiskBadge riskLevel={data.riskLevel} size="sm" />
          </div>
        </div>

        <div className="bg-slate-50/80 rounded-lg p-3 border border-slate-200 dark:bg-zinc-800/40 dark:border-zinc-800">
          <p className="text-[11px] font-bold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Validation</p>
          <div className="mt-1 flex items-center space-x-1">
            {data.validationStatus === 'Passed' ? (
              <Badge variant="emerald" size="sm">✔ Passed</Badge>
            ) : data.validationStatus === 'Warnings' ? (
              <Badge variant="amber" size="sm">⚠️ Warnings</Badge>
            ) : (
              <Badge variant="rose" size="sm">✖ Failed</Badge>
            )}
          </div>
        </div>

        <div className="bg-slate-50/80 rounded-lg p-3 border border-slate-200 dark:bg-zinc-800/40 dark:border-zinc-800">
          <p className="text-[11px] font-bold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Permission</p>
          <div className="mt-1">
            {data.permissionStatus === 'Allowed' ? (
              <Badge variant="emerald" size="sm">✔ Allowed</Badge>
            ) : (
              <Badge variant="rose" size="sm">🔒 Restricted</Badge>
            )}
          </div>
        </div>
      </div>

      {/* Tables Used */}
      {data.tablesUsed && data.tablesUsed.length > 0 && (
        <div className="mt-3 flex items-center space-x-2 text-xs text-slate-500 dark:text-zinc-500">
          <span className="font-medium text-slate-600 dark:text-zinc-400">Tables involved:</span>
          <div className="flex flex-wrap gap-1.5">
            {data.tablesUsed.map((t) => (
              <span
                key={t}
                className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-cyan-700 font-mono text-[11px] dark:bg-zinc-800 dark:border-zinc-700 dark:text-cyan-400"
              >
                {t}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Execute / Confirm Trigger */}
      {status !== 'completed' && (
        <div className="mt-5 pt-4 border-t border-slate-200 flex items-center justify-between dark:border-zinc-800">
          <div className="flex items-center space-x-2">
            {isDangerous ? (
              <span className="flex items-center text-xs text-amber-600 space-x-1 dark:text-amber-400">
                <ShieldAlertIcon size={14} />
                <span>High impact query - confirmation required</span>
              </span>
            ) : (
              <span className="flex items-center text-xs text-emerald-600 space-x-1 dark:text-emerald-400">
                <ShieldCheckIcon size={14} />
                <span>Validated & ready for instant execution</span>
              </span>
            )}
          </div>

          <Button
            variant={isDangerous ? 'danger' : 'primary'}
            size="md"
            onClick={onExecute}
            leftIcon={isDangerous ? <ShieldAlertIcon size={16} /> : <PlayIcon size={16} />}
            isLoading={status === 'executing'}
          >
            {isDangerous ? 'Review & Confirm Execution' : 'Execute Query'}
          </Button>
        </div>
      )}
    </div>
  );
};