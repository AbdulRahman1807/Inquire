import React from 'react';
import type { Conversation } from '../../types';
import { TrashIcon, MessageSquareIcon } from '../common/Icons';

export interface ConversationCardProps {
  conversation: Conversation;
  isActive: boolean;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
}

export const ConversationCard: React.FC<ConversationCardProps> = ({
  conversation,
  isActive,
  onSelect,
  onDelete,
}) => {
  return (
    <div
      onClick={() => onSelect(conversation.id)}
      className={`group relative rounded-xl p-3 cursor-pointer transition-all duration-200 flex items-center justify-between border ${
        isActive
          ? 'bg-cyan-50/90 border-cyan-200 text-cyan-900 font-semibold shadow-sm dark:bg-cyan-500/10 dark:border-cyan-500/20 dark:text-cyan-300'
          : 'bg-slate-50/60 border-slate-200/80 hover:bg-slate-100 hover:border-slate-300 text-slate-700 dark:bg-zinc-800/40 dark:border-zinc-800 dark:hover:bg-zinc-800 dark:hover:border-zinc-700 dark:text-zinc-300'
      }`}
    >
      <div className="flex items-center space-x-2.5 min-w-0 flex-1 pr-2">
        <MessageSquareIcon
          size={16}
          className={isActive ? 'text-cyan-600 shrink-0 dark:text-cyan-400' : 'text-slate-400 shrink-0 dark:text-zinc-500'}
        />
        <span className="text-xs font-medium truncate">{conversation.title}</span>
      </div>

      <div className="flex items-center space-x-1 opacity-0 group-hover:opacity-100 transition-opacity">
        <button
          onClick={(e) => {
            e.stopPropagation();
            onDelete(conversation.id);
          }}
          title="Delete Conversation"
          className="p-1 text-slate-400 hover:text-rose-600 hover:bg-slate-200/60 rounded transition dark:text-zinc-500 dark:hover:text-rose-400 dark:hover:bg-zinc-700"
        >
          <TrashIcon size={13} />
        </button>
      </div>
    </div>
  );
};