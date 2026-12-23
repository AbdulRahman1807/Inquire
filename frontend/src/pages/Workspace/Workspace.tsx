import React, { useState, useRef, useEffect } from 'react';
import type { Message } from '../../types';
import { ConversationSidebar } from '../../components/conversation/ConversationSidebar';
import { ChatBubble } from '../../components/workspace/ChatBubble';
import { TypingAnimation } from '../../components/workspace/TypingAnimation';
import { ConfirmationModal } from '../../components/sql/ConfirmationModal';
import { Input } from '../../components/common/Input';
import { Button } from '../../components/ui/Button';
import { SendIcon, SparklesIcon, DatabaseIcon } from '../../components/common/Icons';
import { useToast } from '../../components/common/ToastContext';
import { requiresConfirmation } from '../../features/workspace/adapters';
import { useWorkspace } from '../../features/workspace/useWorkspace';

export const Workspace: React.FC = () => {
  const {
    conversations,
    activeConversationId,
    activeConversation,
    currentMessages: messages,
    handleSendMessage: onSendMessage,
    handleExecuteQuery: onExecuteQuery,
    handleNewConversation: onNewConversation,
    handleSetDraftConnection,
    selectConversation: onSelectConversation,
    handleDeleteConversation: onDeleteConversation,
    isGenerating,
    connections,
    isLoadingConnections,
  } = useWorkspace();

  const needsConnection = Boolean(activeConversation?.isDraft) && !activeConversation?.connectionId;

  const [inputText, setInputText] = useState('');
  const [pendingConfirmationMessage, setPendingConfirmationMessage] = useState<Message | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const { addToast } = useToast();

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, isGenerating]);

  const canSend = Boolean(activeConversationId) && !needsConnection;

  const handleSend = () => {
    if (!inputText.trim() || !canSend) return;
    onSendMessage(inputText.trim());
    setInputText('');
  };

  const handleSuggestionClick = (text: string) => {
    if (!canSend) return;
    onSendMessage(text);
  };

  // Announced only once the server says it ran. A failure needs no toast: it
  // is shown on the message itself.
  const executeAndNotify = async (msg: Message) => {
    const executed = await onExecuteQuery(msg.id);
    if (executed) {
      addToast('Query executed', `${msg.sqlReview?.queryType} statement completed`, 'success');
    }
  };

  const handleExecuteClick = (msgId: string) => {
    const msg = messages.find((m) => m.id === msgId);
    if (!msg || !msg.sqlReview) return;

    if (requiresConfirmation(msg.sqlReview.queryType)) {
      setPendingConfirmationMessage(msg);
    } else {
      executeAndNotify(msg);
    }
  };

  const handleModalConfirmExecution = () => {
    if (pendingConfirmationMessage) {
      executeAndNotify(pendingConfirmationMessage);
      setPendingConfirmationMessage(null);
    }
  };

  return (
    <div className="flex-1 flex h-full overflow-hidden bg-slate-50 text-slate-900 dark:bg-zinc-950 dark:text-zinc-100">
      {/* Conversation Sidebar (Module 2) */}
      <ConversationSidebar
        conversations={conversations}
        activeConversationId={activeConversationId}
        onNewConversation={onNewConversation}
        onSelectConversation={onSelectConversation}
        onDeleteConversation={onDeleteConversation}
      />

      {/* Main Chat Workspace Area (Module 1) */}
      <main className="flex-1 flex flex-col h-full min-w-0 bg-slate-50 dark:bg-zinc-950">
        {/* Messages Feed Feed */}
        <div className="flex-1 overflow-y-auto p-6 sm:p-8 space-y-6">
          {!activeConversationId ? (
            <div className="max-w-md mx-auto my-16 text-center space-y-4">
              <DatabaseIcon size={40} className="mx-auto text-slate-300 dark:text-zinc-700" />
              <h2 className="text-lg font-semibold text-slate-800 dark:text-zinc-200">No conversation selected</h2>
              <p className="text-sm text-slate-500 dark:text-zinc-500">Start a new conversation to begin asking your database questions.</p>
              <Button variant="primary" onClick={onNewConversation}>New Conversation</Button>
            </div>
          ) : needsConnection ? (
            <div className="max-w-md mx-auto my-16 text-center space-y-4">
              <DatabaseIcon size={40} className="mx-auto text-slate-300 dark:text-zinc-700" />
              <h2 className="text-lg font-semibold text-slate-800 dark:text-zinc-200">Choose a database connection</h2>
              {isLoadingConnections ? (
                <p className="text-sm text-slate-500 dark:text-zinc-500">Loading connections...</p>
              ) : connections.length === 0 ? (
                <p className="text-sm text-slate-500 dark:text-zinc-500">
                  No database connections yet. Add one from the Connections page before starting a conversation.
                </p>
              ) : (
                <div className="space-y-3">
                  <p className="text-sm text-slate-500 dark:text-zinc-500">This conversation will only talk to the connection you pick here.</p>
                  <select
                    defaultValue=""
                    onChange={(e) => {
                      if (e.target.value && activeConversationId) {
                        handleSetDraftConnection(activeConversationId, e.target.value);
                      }
                    }}
                    className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900 focus:outline-none focus:border-cyan-500 dark:bg-zinc-900 dark:border-zinc-700 dark:text-zinc-100"
                  >
                    <option value="" disabled>Select a connection...</option>
                    {connections.map((c) => (
                      <option key={c.id} value={c.id}>{c.name}</option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          ) : messages.length === 0 ? (
            <div className="max-w-3xl mx-auto my-8 space-y-8 animate-fade-in">
              {/* Welcome Card */}
              <div className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-white via-slate-50 to-cyan-50/50 p-8 border border-slate-200 shadow-md dark:from-zinc-900 dark:via-zinc-900 dark:to-cyan-950/30 dark:border-zinc-800">
                <div className="absolute top-0 right-0 p-6 opacity-10 pointer-events-none text-cyan-600 dark:text-cyan-400">
                  <DatabaseIcon size={160} />
                </div>

                <div className="relative z-10 space-y-3">
                  <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full bg-cyan-50 border border-cyan-200 text-cyan-700 text-xs font-medium dark:bg-cyan-500/10 dark:border-cyan-500/20 dark:text-cyan-400">
                    <SparklesIcon size={14} />
                    <span>Inquire AI Natural Language Engine</span>
                  </div>

                  <h2 className="text-3xl font-extrabold text-slate-900 tracking-tight dark:text-zinc-100">
                    Ask your Database Anything
                  </h2>

                  <p className="text-sm text-slate-600 max-w-xl leading-relaxed dark:text-zinc-400">
                    Type plain English questions to instantly generate optimized SQL queries, review security risks, and execute live data operations.
                  </p>
                </div>
              </div>

              {/* Suggested Questions Grid */}
              <div className="space-y-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400 dark:text-zinc-600">
                  Suggested Starter Queries
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <button
                    onClick={() => handleSuggestionClick('Show all active customers ordered by signup date')}
                    className="p-4 rounded-xl bg-white border border-slate-200 hover:border-cyan-400 hover:shadow-md text-left transition-all group dark:bg-zinc-900 dark:border-zinc-800 dark:hover:border-cyan-600"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-cyan-700 group-hover:text-cyan-800 dark:text-cyan-400 dark:group-hover:text-cyan-300">SELECT Query</span>
                      <span className="text-[10px] text-emerald-600 font-mono font-semibold dark:text-emerald-400">🟢 LOW RISK</span>
                    </div>
                    <p className="text-sm text-slate-800 mt-1 font-medium dark:text-zinc-200">
                      "Show all active customers ordered by signup date"
                    </p>
                  </button>

                  <button
                    onClick={() => handleSuggestionClick('Calculate total revenue and order count for this month')}
                    className="p-4 rounded-xl bg-white border border-slate-200 hover:border-cyan-400 hover:shadow-md text-left transition-all group dark:bg-zinc-900 dark:border-zinc-800 dark:hover:border-cyan-600"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-cyan-700 group-hover:text-cyan-800 dark:text-cyan-400 dark:group-hover:text-cyan-300">Aggregation</span>
                      <span className="text-[10px] text-emerald-600 font-mono font-semibold dark:text-emerald-400">🟢 LOW RISK</span>
                    </div>
                    <p className="text-sm text-slate-800 mt-1 font-medium dark:text-zinc-200">
                      "Calculate total revenue and order count for this month"
                    </p>
                  </button>

                  <button
                    onClick={() => handleSuggestionClick('Update customer status to VIP for orders over $5000')}
                    className="p-4 rounded-xl bg-white border border-slate-200 hover:border-amber-400 hover:shadow-md text-left transition-all group dark:bg-zinc-900 dark:border-zinc-800 dark:hover:border-amber-600"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-amber-600 group-hover:text-amber-700 dark:text-amber-400 dark:group-hover:text-amber-300">UPDATE Query</span>
                      <span className="text-[10px] text-amber-600 font-mono font-semibold dark:text-amber-400">🟡 MEDIUM RISK</span>
                    </div>
                    <p className="text-sm text-slate-800 mt-1 font-medium dark:text-zinc-200">
                      "Update customer status to VIP for orders over $5000"
                    </p>
                  </button>

                  <button
                    onClick={() => handleSuggestionClick('Delete inactive user accounts created before 2023')}
                    className="p-4 rounded-xl bg-white border border-slate-200 hover:border-rose-400 hover:shadow-md text-left transition-all group dark:bg-zinc-900 dark:border-zinc-800 dark:hover:border-rose-600"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-rose-600 group-hover:text-rose-700 dark:text-rose-400 dark:group-hover:text-rose-300">DELETE Query</span>
                      <span className="text-[10px] text-rose-600 font-mono font-semibold dark:text-rose-400">🔴 HIGH RISK</span>
                    </div>
                    <p className="text-sm text-slate-800 mt-1 font-medium dark:text-zinc-200">
                      "Delete inactive user accounts created before 2023"
                    </p>
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <div className="space-y-6 max-w-4xl mx-auto">
              {messages.map((msg) => (
                <ChatBubble
                  key={msg.id}
                  message={msg}
                  onExecute={handleExecuteClick}
                />
              ))}

              {isGenerating && (
                <div className="max-w-4xl mx-auto">
                  <TypingAnimation stageText="Analyzing schema & writing validated SQL..." />
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>
          )}
        </div>

        {/* Input Bar */}
        <div className="p-4 sm:p-6 border-t border-slate-200 bg-white/90 backdrop-blur-xl shadow-lg dark:border-zinc-800 dark:bg-zinc-950/90">
          <div className="max-w-4xl mx-auto flex items-center space-x-3">
            <div className="flex-1">
              <Input
                placeholder="Ask SQL questions in plain English (e.g. 'List top 10 products by sales')..."
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handleSend();
                  }
                }}
                disabled={isGenerating || !canSend}
                className="py-3 text-sm"
              />
            </div>
            <Button
              variant="primary"
              size="lg"
              onClick={handleSend}
              isLoading={isGenerating}
              disabled={!inputText.trim() || !canSend}
              leftIcon={<SendIcon size={16} />}
            >
              Ask AI
            </Button>
          </div>
          <p className="text-[11px] text-slate-500 text-center mt-2.5 dark:text-zinc-500">
            Press <kbd className="px-1 py-0.5 rounded bg-slate-100 border border-slate-200 font-mono text-slate-600 dark:bg-zinc-800 dark:border-zinc-700 dark:text-zinc-400">Enter</kbd> to submit. High-risk operations require explicit authorization before execution.
          </p>
        </div>
      </main>

      {/* Confirmation Modal Drawer */}
      <ConfirmationModal
        isOpen={Boolean(pendingConfirmationMessage)}
        onClose={() => setPendingConfirmationMessage(null)}
        onConfirm={handleModalConfirmExecution}
        data={pendingConfirmationMessage?.sqlReview}
      />
    </div>
  );
};
export default Workspace;
