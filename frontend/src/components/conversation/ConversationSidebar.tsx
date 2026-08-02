import React, { useState, useMemo } from 'react';
import type { Conversation } from '../../types';
import { ConversationCard } from './ConversationCard';
import { Button } from '../ui/Button';
import { Input } from '../common/Input';
import { PlusIcon, SearchIcon, MessageSquareIcon } from '../common/Icons';

export interface ConversationSidebarProps {
  conversations: Conversation[];
  activeConversationId: string | null;
  onNewConversation: () => void;
  onSelectConversation: (id: string) => void;
  onDeleteConversation: (id: string) => void;
}

export const ConversationSidebar: React.FC<ConversationSidebarProps> = ({
  conversations,
  activeConversationId,
  onNewConversation,
  onSelectConversation,
  onDeleteConversation,
}) => {
  const [searchTerm, setSearchTerm] = useState('');

  const filteredConversations = useMemo(() => {
    if (!searchTerm.trim()) return conversations;
    return conversations.filter((c) =>
      c.title.toLowerCase().includes(searchTerm.toLowerCase())
    );
  }, [conversations, searchTerm]);

  const groups = useMemo(() => {
    const map: Record<string, Conversation[]> = {
      Today: [],
      Yesterday: [],
      'Previous 7 Days': [],
      Older: [],
    };

    filteredConversations.forEach((c) => {
      if (map[c.group]) {
        map[c.group].push(c);
      } else {
        map.Older.push(c);
      }
    });

    return map;
  }, [filteredConversations]);

  return (
    <aside className="w-72 bg-white border-r border-slate-200 flex flex-col h-full shrink-0 shadow-sm select-none dark:bg-zinc-900 dark:border-zinc-800">
      {/* Header & New Conversation */}
      <div className="p-4 border-b border-slate-200 space-y-3 dark:border-zinc-800">
        <div className="flex items-center space-x-2">
          <div className="w-7 h-7 rounded-lg bg-cyan-600 flex items-center justify-center text-white font-bold dark:bg-cyan-500 dark:text-zinc-950">
            <MessageSquareIcon size={16} />
          </div>
          <span className="text-sm font-bold text-slate-800 tracking-wide uppercase dark:text-zinc-200">
            Conversations
          </span>
        </div>

        <Button
          variant="primary"
          size="md"
          className="w-full"
          leftIcon={<PlusIcon size={16} />}
          onClick={onNewConversation}
        >
          New Conversation
        </Button>

        <Input
          placeholder="Search history..."
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
          leftIcon={<SearchIcon size={15} />}
        />
      </div>

      {/* Grouped Conversations List */}
      <div className="flex-1 overflow-y-auto p-3 space-y-5">
        {Object.entries(groups).map(([groupTitle, list]) => {
          if (list.length === 0) return null;
          return (
            <div key={groupTitle}>
              <h4 className="text-[11px] font-bold text-slate-400 uppercase tracking-wider mb-2 px-2 dark:text-zinc-600">
                {groupTitle} ({list.length})
              </h4>
              <div className="space-y-1.5">
                {list.map((c) => (
                  <ConversationCard
                    key={c.id}
                    conversation={c}
                    isActive={c.id === activeConversationId}
                    onSelect={onSelectConversation}
                    onDelete={onDeleteConversation}
                  />
                ))}
              </div>
            </div>
          );
        })}

        {filteredConversations.length === 0 && (
          <div className="p-6 text-center text-xs text-slate-500 dark:text-zinc-500">
            No matching conversations found
          </div>
        )}
      </div>
    </aside>
  );
};