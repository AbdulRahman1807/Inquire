import React from 'react';
import type { Message } from '../../types';
import { QueryStatusBadge } from '../query/QueryStatusBadge';
import { SQLReview } from '../sql/SQLReview';
import { ResultViewer } from '../results/ResultViewer';
import { SparklesIcon, UserIcon } from '../common/Icons';
import { resultHeadline, writeHeadline } from '../../features/visualization/summarize';

export interface ChatBubbleProps {
  message: Message;
  onExecute: (msgId: string) => void;
}

export const ChatBubble: React.FC<ChatBubbleProps> = ({ message, onExecute }) => {
  const isUser = message.sender === 'user';

  const result = message.executionResult;
  const queryType = message.sqlReview?.queryType;
  const isWrite = queryType !== undefined && queryType !== 'SELECT';
  const headline = React.useMemo(() => {
    if (!result) return null;
    if (isWrite) return writeHeadline(queryType, result.affectedRows);
    return resultHeadline(result.columns, result.rows, result.rows.length < result.totalCount);
  }, [result, isWrite, queryType]);

  return (
    <div className={`flex items-start space-x-3 max-w-4xl ${isUser ? 'ml-auto flex-row-reverse space-x-reverse' : ''}`}>
      {/* Avatar */}
      <div
        className={`w-9 h-9 rounded-full flex items-center justify-center shrink-0 border shadow-sm ${
          isUser
            ? 'bg-cyan-600 border-cyan-500 text-white font-bold dark:bg-cyan-500 dark:border-cyan-400 dark:text-zinc-950'
            : 'bg-white border-slate-200 text-cyan-600 dark:bg-zinc-900 dark:border-zinc-800 dark:text-cyan-400'
        }`}
      >
        {isUser ? <UserIcon size={18} /> : <SparklesIcon size={18} />}
      </div>

      {/* Bubble Container */}
      <div className={`flex-1 min-w-0 ${isUser ? 'text-right' : 'text-left'}`}>
        {/* Header (Sender & Timestamp) */}
        <div className={`flex items-center space-x-2 mb-1.5 ${isUser ? 'justify-end' : 'justify-start'}`}>
          <span className="text-xs font-semibold text-slate-700 dark:text-zinc-300">
            {isUser ? 'You' : 'Inquire AI'}
          </span>
          <span className="text-[11px] text-slate-400 dark:text-zinc-600">{message.timestamp}</span>
          {message.status && !isUser && (
            <QueryStatusBadge status={message.status} size="sm" />
          )}
        </div>

        {/* Text Content */}
        {message.text && (
          <div
            className={`rounded-2xl p-4 text-sm leading-relaxed inline-block shadow-sm ${
              isUser
                ? 'bg-cyan-600 text-white font-medium rounded-tr-none dark:bg-cyan-500 dark:text-zinc-950'
                : 'bg-white border border-slate-200 text-slate-800 rounded-tl-none dark:bg-zinc-900 dark:border-zinc-800 dark:text-zinc-200'
            }`}
          >
            <p className="whitespace-pre-wrap">{message.text}</p>

            {/* What actually came back. Computed from the rows, never written
                by the model: the answer above is produced before the query
                runs, so anything it claimed about results would be invention. */}
            {headline && (
              <p className="mt-2 pt-2 border-t border-slate-200 text-xs text-slate-600 dark:border-zinc-800 dark:text-zinc-400">
                {headline}
              </p>
            )}
          </div>
        )}

        {/* Error Banner */}
        {message.errorMessage && !isUser && (
          <div className="mt-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700 inline-block dark:border-rose-500/20 dark:bg-rose-500/10 dark:text-rose-400">
            {message.errorMessage}
          </div>
        )}

        {/* Embedded SQL Review Panel */}
        {message.sqlReview && !isUser && (
          <SQLReview
            data={message.sqlReview}
            status={message.status || 'completed'}
            onExecute={() => onExecute(message.id)}
          />
        )}

        {/* Embedded Result Viewer. A write has no rows to show. */}
        {message.executionResult && !isWrite && message.status === 'completed' && !isUser && (
          <ResultViewer result={message.executionResult} />
        )}
      </div>
    </div>
  );
};
