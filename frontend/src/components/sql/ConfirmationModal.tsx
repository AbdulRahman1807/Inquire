import React, { useState } from 'react';
import { Modal } from '../common/Modal';
import { Button } from '../ui/Button';
import { RiskBadge } from '../query/QueryStatusBadge';
import type { SQLReviewData } from '../../types';
import { ShieldAlertIcon, AlertTriangleIcon } from '../common/Icons';
import { cn } from '../../lib/cn';

export interface ConfirmationModalProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: () => void;
  data?: SQLReviewData;
}

export const ConfirmationModal: React.FC<ConfirmationModalProps> = ({
  isOpen,
  onClose,
  onConfirm,
  data,
}) => {
  const [understood, setUnderstood] = useState(false);
  const [confirmInput, setConfirmInput] = useState('');

  if (!data) return null;

  // CRITICAL (DDL: CREATE/ALTER/DROP/TRUNCATE/GRANT/REVOKE) is a different
  // risk category from row-level DML -- schema-level, often irreversible,
  // can cascade to dependent objects. A checkbox is enough friction for
  // "you updated some rows"; typing CONFIRM is the higher bar for
  // "you're about to change the shape of the database."
  const requiresTyping = data.riskLevel === 'CRITICAL';
  const isConfirmDisabled = requiresTyping
    ? confirmInput.trim().toUpperCase() !== 'CONFIRM'
    : !understood;

  const handleConfirm = () => {
    onConfirm();
    setUnderstood(false);
    setConfirmInput('');
    onClose();
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      size="lg"
      title="High Risk Query Confirmation"
      description="You are about to execute a potentially destructive query against your database."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel Execution
          </Button>
          <Button
            variant="danger"
            onClick={handleConfirm}
            disabled={isConfirmDisabled}
            leftIcon={<ShieldAlertIcon size={16} />}
          >
            I Understand, Execute Query
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {/* Impact — deliberately first, and larger than the SQL below it.
            Everyone approving this was hired for a job that isn't reading
            SQL, so "1,247 rows in production_orders" is the only line here
            most of them can actually evaluate. */}
        {data.preview && (
          <div
            className={cn(
              'rounded-xl p-4 border',
              data.preview.error
                ? 'bg-amber-50 border-amber-200 dark:bg-amber-500/10 dark:border-amber-500/20'
                : 'bg-slate-50 border-slate-200 dark:bg-zinc-800/60 dark:border-zinc-800',
            )}
          >
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500 dark:text-zinc-400">
              What this will do
            </p>
            <p
              className={cn(
                'mt-1.5 text-base font-semibold leading-snug',
                data.preview.error
                  ? 'text-amber-900 dark:text-amber-300'
                  : 'text-slate-900 dark:text-zinc-100',
              )}
            >
              {data.preview.summary}
            </p>
            {data.preview.counted && (
              <p className="mt-1.5 text-xs text-slate-500 dark:text-zinc-400">
                Measured by running this statement and undoing it — nothing has changed yet.
              </p>
            )}
          </div>
        )}

        {/* Risk Banner */}
        <div className="bg-rose-50 border border-rose-200 rounded-xl p-4 flex items-start space-x-3 dark:bg-rose-500/10 dark:border-rose-500/20">
          <AlertTriangleIcon className="text-rose-600 shrink-0 mt-0.5 dark:text-rose-400" size={20} />
          <div>
            <div className="flex items-center space-x-2">
              <h4 className="text-sm font-semibold text-rose-900 dark:text-rose-300">
                {data.queryType} Action Detected
              </h4>
              <RiskBadge riskLevel={data.riskLevel} size="sm" />
            </div>
            <p className="text-xs text-rose-700 mt-1 leading-relaxed dark:text-rose-400">
              {data.queryType === 'DDL'
                ? 'This statement will change the structure of your database'
                : data.queryType === 'INSERT'
                  ? 'This query will add records to your database'
                  : 'This query will modify or delete records in your database'}
              {data.tablesUsed && data.tablesUsed.length > 0 && (
                <>
                  {' '}
                  tables: <strong className="text-rose-950 font-mono dark:text-rose-200">{data.tablesUsed.join(', ')}</strong>
                </>
              )}
              . This operation cannot be automatically undone.
            </p>
          </div>
        </div>

        {/* SQL Snippet */}
        <div className="bg-slate-950 rounded-lg p-3.5 border border-slate-800">
          <p className="text-xs font-medium text-slate-400 mb-2 uppercase tracking-wider">Target SQL Statement</p>
          <pre className="text-xs font-mono text-cyan-300 overflow-x-auto whitespace-pre-wrap leading-relaxed">
            {data.sql}
          </pre>
        </div>

        {/* Verification Check */}
        <div className="bg-slate-50 rounded-lg p-4 border border-slate-200 space-y-3 dark:bg-zinc-800/60 dark:border-zinc-800">
          {requiresTyping ? (
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1.5 dark:text-zinc-300">
                Type <strong className="text-rose-600 font-mono dark:text-rose-400">CONFIRM</strong> to authorize this schema
                change:
              </label>
              <input
                type="text"
                value={confirmInput}
                onChange={(e) => setConfirmInput(e.target.value)}
                placeholder="Type CONFIRM here..."
                className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:border-rose-500 font-mono dark:bg-zinc-900 dark:border-zinc-700 dark:text-zinc-100 dark:placeholder-zinc-600"
              />
            </div>
          ) : (
            <label className="flex items-center space-x-2.5 cursor-pointer text-xs text-slate-700 select-none dark:text-zinc-300">
              <input
                type="checkbox"
                checked={understood}
                onChange={(e) => setUnderstood(e.target.checked)}
                className="w-4 h-4 rounded border-slate-300 bg-white text-rose-600 focus:ring-rose-500 dark:bg-zinc-900 dark:border-zinc-700"
              />
              <span>I confirm that I have reviewed the SQL statement and accept all execution risks.</span>
            </label>
          )}
        </div>
      </div>
    </Modal>
  );
};
