import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { Conversation } from '../../types';
import { Card } from '../../components/common/Card';
import { Input } from '../../components/common/Input';
import { Button } from '../../components/ui/Button';
import { Table, type Column } from '../../components/common/Table';
import { Modal } from '../../components/common/Modal';
import { SearchIcon, PlusIcon, TrashIcon, MessageSquareIcon, SparklesIcon } from '../../components/common/Icons';
import { useToast } from '../../components/common/ToastContext';
import { useWorkspace } from '../../features/workspace/useWorkspace';

export const Conversations: React.FC = () => {
  const {
    conversations,
    handleNewConversation,
    selectConversation,
    handleDeleteConversation: onDeleteConversation,
  } = useWorkspace();
  const navigate = useNavigate();

  const onSelectConversation = (id: string) => {
    selectConversation(id);
    navigate('/workspace');
  };

  const onNewConversation = () => {
    handleNewConversation();
    navigate('/workspace');
  };

  const [searchTerm, setSearchTerm] = useState('');
  const [selectedGroup, setSelectedGroup] = useState<string>('All');
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null);

  const { addToast } = useToast();

  const filtered = conversations.filter((c) => {
    const matchesSearch = c.title.toLowerCase().includes(searchTerm.toLowerCase());
    const matchesGroup = selectedGroup === 'All' || c.group === selectedGroup;
    return matchesSearch && matchesGroup;
  });

  const handleDeleteConfirm = () => {
    if (deleteTargetId) {
      onDeleteConversation(deleteTargetId);
      addToast('Conversation Deleted', 'The conversation was removed from your history', 'info');
      setDeleteTargetId(null);
    }
  };

  const columns: Column<Conversation>[] = [
    {
      key: 'title',
      title: 'Conversation Title',
      sortable: true,
      render: (c) => (
        <div className="flex items-center space-x-3">
          <div className="w-8 h-8 rounded-lg bg-cyan-50 border border-cyan-200 flex items-center justify-center text-cyan-600 dark:bg-cyan-500/10 dark:border-cyan-500/20 dark:text-cyan-400">
            <MessageSquareIcon size={16} />
          </div>
          <div>
            <button
              onClick={() => onSelectConversation(c.id)}
              className="font-semibold text-slate-900 hover:text-cyan-600 transition text-left cursor-pointer dark:text-zinc-100 dark:hover:text-cyan-400"
            >
              {c.title}
            </button>
            <p className="text-xs text-slate-400 dark:text-zinc-600">ID: {c.id}</p>
          </div>
        </div>
      ),
    },
    {
      key: 'group',
      title: 'Timeline Group',
      sortable: true,
      render: (c) => (
        <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-slate-100 text-slate-700 border border-slate-200 dark:bg-zinc-800 dark:text-zinc-300 dark:border-zinc-700">
          {c.group}
        </span>
      ),
    },
    {
      key: 'messageCount',
      title: 'Messages',
      sortable: true,
      align: 'center',
      render: (c) => (
        <span className="font-mono text-cyan-600 font-medium dark:text-cyan-400">{c.messageCount} msgs</span>
      ),
    },
    {
      key: 'updatedAt',
      title: 'Last Active',
      sortable: true,
      render: (c) => <span className="text-xs text-slate-500 dark:text-zinc-500">{c.updatedAt}</span>,
    },
    {
      key: 'actions',
      title: 'Actions',
      align: 'right',
      render: (c) => (
        <div className="flex items-center justify-end space-x-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => onSelectConversation(c.id)}
            leftIcon={<SparklesIcon size={14} />}
          >
            Open
          </Button>
          <Button
            variant="ghost"
            size="sm"
            className="text-rose-600 hover:bg-rose-50 dark:text-rose-400 dark:hover:bg-rose-500/10"
            onClick={() => setDeleteTargetId(c.id)}
          >
            <TrashIcon size={14} />
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="flex-1 bg-slate-50 text-slate-900 overflow-y-auto p-8 space-y-8 dark:bg-zinc-950 dark:text-zinc-100">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <h2 className="text-2xl font-extrabold text-slate-900 tracking-tight dark:text-zinc-100">
              Conversations History
            </h2>
            <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-cyan-50 text-cyan-700 border border-cyan-200 dark:bg-cyan-500/10 dark:text-cyan-400 dark:border-cyan-500/20">
              Module 2
            </span>
          </div>
          <p className="text-sm text-slate-500 mt-1 dark:text-zinc-500">
            Manage, search, and organize past natural language query threads.
          </p>
        </div>

        <Button
          variant="primary"
          size="lg"
          leftIcon={<PlusIcon size={18} />}
          onClick={onNewConversation}
        >
          New Conversation
        </Button>
      </div>

      {/* Metrics Banner */}
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
        <Card variant="glass">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Total Conversations</p>
          <p className="text-3xl font-extrabold text-slate-900 mt-2 dark:text-zinc-100">{conversations.length}</p>
        </Card>
        <Card variant="glass">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Active Today</p>
          <p className="text-3xl font-extrabold text-cyan-600 mt-2 dark:text-cyan-400">
            {conversations.filter((c) => c.group === 'Today').length}
          </p>
        </Card>
        <Card variant="glass">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Total Messages</p>
          <p className="text-3xl font-extrabold text-emerald-600 mt-2 dark:text-emerald-400">
            {conversations.reduce((acc, c) => acc + c.messageCount, 0)}
          </p>
        </Card>
        <Card variant="glass">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider dark:text-zinc-500">Time Coverage</p>
          <p className="text-3xl font-extrabold text-cyan-600 mt-2 dark:text-cyan-400">Last 30 Days</p>
        </Card>
      </div>

      {/* Filter & Search Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white p-4 rounded-xl border border-slate-200 shadow-sm dark:bg-zinc-900 dark:border-zinc-800">
        <div className="w-full sm:w-80">
          <Input
            placeholder="Search conversation title..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            leftIcon={<SearchIcon size={16} />}
          />
        </div>

        <div className="flex items-center space-x-2">
          {['All', 'Today', 'Yesterday', 'Previous 7 Days', 'Older'].map((group) => (
            <button
              key={group}
              onClick={() => setSelectedGroup(group)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer ${
                selectedGroup === group
                  ? 'bg-cyan-600 text-white font-bold shadow-sm dark:bg-cyan-500 dark:text-zinc-950'
                  : 'bg-slate-100 text-slate-600 hover:text-slate-900 hover:bg-slate-200 dark:bg-zinc-800 dark:text-zinc-400 dark:hover:text-zinc-100 dark:hover:bg-zinc-700'
              }`}
            >
              {group}
            </button>
          ))}
        </div>
      </div>

      {/* Conversations Table */}
      <Table
        columns={columns}
        data={filtered}
        keyExtractor={(c) => c.id}
        emptyMessage="No conversations found in this category"
      />

      {/* Delete Confirmation Modal */}
      <Modal
        isOpen={Boolean(deleteTargetId)}
        onClose={() => setDeleteTargetId(null)}
        title="Delete Conversation"
        description="Are you sure you want to permanently delete this conversation and all associated query logs?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteTargetId(null)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={handleDeleteConfirm} leftIcon={<TrashIcon size={16} />}>
              Delete Permanently
            </Button>
          </>
        }
      >
        <p className="text-sm text-slate-600 dark:text-zinc-400">
          This action will remove the conversation history thread. This cannot be undone.
        </p>
      </Modal>
    </div>
  );
};
export default Conversations;
