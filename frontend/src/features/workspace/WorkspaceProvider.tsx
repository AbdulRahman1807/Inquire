import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { extractErrorMessage } from '../../lib/apiErrors'
import { apiClient } from '../../services/api/client'
import type { BackendConnectionOption, Conversation, Message } from '../../types'
import {
  deriveDisplayTitle,
  toAssistantMessage,
  toConversation,
  toFailedConfirmation,
  toMessage,
} from './adapters'
import { WorkspaceContext, type WorkspaceContextValue } from './workspaceContext'

type WorkspaceProviderProps = {
  children: ReactNode
}

export function WorkspaceProvider({ children }: WorkspaceProviderProps) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messagesMap, setMessagesMap] = useState<Record<string, Message[]>>({});
  const [isGenerating, setIsGenerating] = useState(false);
  const [isLoadingConversations, setIsLoadingConversations] = useState(true);
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);
  const [loadedDetailIds, setLoadedDetailIds] = useState<Set<string>>(new Set());
  const [connections, setConnections] = useState<BackendConnectionOption[]>([]);
  const [isLoadingConnections, setIsLoadingConnections] = useState(true);

  useEffect(() => {
    let cancelled = false;

    async function loadConversations() {
      try {
        const backendConversations = await apiClient.listConversations();
        if (cancelled) return;
        const mapped = backendConversations.map((c) => toConversation(c));
        setConversations(mapped);
        setIsLoadingConversations(false);
        if (mapped.length === 0) return;

        const { id } = mapped[0];
        setActiveConversationId(id);
        setIsLoadingMessages(true);
        const detail = await apiClient.getConversation(id);
        if (cancelled) return;
        setMessagesMap((prev) => ({ ...prev, [id]: detail.messages.map(toMessage) }));
        setLoadedDetailIds((prev) => new Set(prev).add(id));
      } catch {
        // Leave conversations empty -- the sidebar's existing empty state
        // covers this. If only the messages failed, selecting the
        // conversation fetches them again.
      } finally {
        if (!cancelled) {
          setIsLoadingConversations(false);
          setIsLoadingMessages(false);
        }
      }
    }

    void loadConversations();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function loadConnections() {
      try {
        const options = await apiClient.listConnectionOptions();
        if (!cancelled) setConnections(options);
      } catch {
        // Leave connections empty -- the new-conversation flow shows its own
        // empty state pointing at the Connections admin page.
      } finally {
        if (!cancelled) setIsLoadingConnections(false);
      }
    }

    void loadConnections();
    return () => {
      cancelled = true;
    };
  }, []);

  const activeConversation = conversations.find((c) => c.id === activeConversationId);
  const currentMessages = useMemo(
    () => (activeConversationId ? messagesMap[activeConversationId] ?? [] : []),
    [messagesMap, activeConversationId],
  );

  const selectConversation = useCallback(
    (id: string) => {
      setActiveConversationId(id);

      const conversation = conversations.find((c) => c.id === id);
      if (!conversation || conversation.isDraft || loadedDetailIds.has(id)) return;

      setIsLoadingMessages(true);
      apiClient
        .getConversation(id)
        .then((detail) => {
          const messages = detail.messages.map(toMessage);
          setMessagesMap((prev) => ({ ...prev, [id]: messages }));
          setConversations((prev) =>
            prev.map((c) => (c.id === id ? { ...c, messageCount: messages.length } : c)),
          );
          // Only mark as loaded on success -- a failed fetch should be
          // retried the next time this conversation is selected, not
          // permanently stuck showing a stale error bubble.
          setLoadedDetailIds((prev) => new Set(prev).add(id));
        })
        .catch((error) => {
          const errorBubble: Message = {
            id: `error-${id}`,
            conversationId: id,
            sender: 'ai',
            text: '',
            timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
            status: 'failed',
            errorMessage: extractErrorMessage(error, 'Could not load this conversation.'),
          };
          setMessagesMap((prev) => ({ ...prev, [id]: [errorBubble] }));
        })
        .finally(() => setIsLoadingMessages(false));
    },
    [conversations, loadedDetailIds],
  );

  const handleNewConversation = useCallback(() => {
    setIsLoadingConnections(true);
    apiClient
      .listConnectionOptions()
      .then((freshConnections) => {
        setConnections(freshConnections);

        const draftId = `draft-${Date.now()}`;
        const now = new Date().toISOString();
        const draft: Conversation = {
          id: draftId,
          // Never auto-select, even with exactly one connection -- always a
          // conscious, visible choice rather than an implicit one.
          connectionId: '',
          title: 'New conversation',
          createdAt: now,
          updatedAt: now,
          group: 'Today',
          messageCount: 0,
          isDraft: true,
        };
        setConversations((prev) => [draft, ...prev]);
        setMessagesMap((prev) => ({ ...prev, [draftId]: [] }));
        setActiveConversationId(draftId);
      })
      .finally(() => setIsLoadingConnections(false));
  }, []);

  const handleSetDraftConnection = useCallback((conversationId: string, connectionId: string) => {
    setConversations((prev) =>
      prev.map((c) => (c.id === conversationId ? { ...c, connectionId } : c)),
    );
  }, []);

  const handleDeleteConversation = useCallback(
    (id: string) => {
      const conversation = conversations.find((c) => c.id === id);

      const removeLocal = () => {
        const remaining = conversations.filter((c) => c.id !== id);
        setConversations(remaining);
        setMessagesMap((prev) => {
          const next = { ...prev };
          delete next[id];
          return next;
        });
        if (activeConversationId === id) {
          setActiveConversationId(remaining[0]?.id ?? null);
        }
      };

      if (!conversation || conversation.isDraft) {
        removeLocal();
        return;
      }

      apiClient
        .deleteConversation(id)
        .then(removeLocal)
        .catch(() => {
          // Leave it in place -- silently dropping it locally when the
          // server-side delete failed would be misleading.
        });
    },
    [conversations, activeConversationId],
  );

  const handleSendMessage = useCallback(
    (userText: string) => {
      if (!activeConversationId) return;
      const conversation = conversations.find((c) => c.id === activeConversationId);
      if (!conversation || !conversation.connectionId) return;

      const conversationId = activeConversationId;
      const userMessage: Message = {
        id: `msg-${Date.now()}`,
        conversationId,
        sender: 'user',
        text: userText,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };

      setMessagesMap((prev) => ({
        ...prev,
        [conversationId]: [...(prev[conversationId] ?? []), userMessage],
      }));
      setIsGenerating(true);

      apiClient
        .sendChatMessage({
          connectionId: conversation.connectionId,
          message: userText,
          conversationId: conversation.isDraft ? undefined : conversation.id,
        })
        .then((chatResponse) => {
          const assistantMessage = toAssistantMessage(chatResponse);
          const realId = chatResponse.conversation_id;
          const isPromoting = Boolean(conversation.isDraft) && realId !== conversationId;

          setMessagesMap((prev) => {
            const next = { ...prev };
            const combined = [...(next[conversationId] ?? []), assistantMessage];
            if (isPromoting) {
              delete next[conversationId];
              next[realId] = combined;
            } else {
              next[conversationId] = combined;
            }
            return next;
          });

          setConversations((prev) =>
            prev.map((c) => {
              if (c.id !== conversationId) return c;
              return {
                ...c,
                id: isPromoting ? realId : c.id,
                isDraft: false,
                title: c.isDraft ? deriveDisplayTitle(userText) : c.title,
                updatedAt: new Date().toISOString(),
                // A draft's first round trip is always exactly one user +
                // one assistant message; existing conversations add two.
                messageCount: isPromoting ? 2 : c.messageCount + 2,
              };
            }),
          );

          if (isPromoting) {
            setLoadedDetailIds((prev) => new Set(prev).add(realId));
            setActiveConversationId(realId);
          }
        })
        .catch((error) => {
          const errorBubble: Message = {
            id: `msg-error-${Date.now()}`,
            conversationId,
            sender: 'ai',
            text: '',
            timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
            status: 'failed',
            errorMessage: extractErrorMessage(error, 'Something went wrong generating that query.'),
          };
          setMessagesMap((prev) => ({
            ...prev,
            [conversationId]: [...(prev[conversationId] ?? []), errorBubble],
          }));
        })
        .finally(() => setIsGenerating(false));
    },
    [activeConversationId, conversations],
  );

  const handleExecuteQuery = useCallback(
    async (messageId: string) => {
      if (!activeConversationId) return false;
      const conversationId = activeConversationId;

      return apiClient
        .confirmChatMessage(messageId)
        .then((chatResponse) => {
          const confirmed = toAssistantMessage(chatResponse);
          setMessagesMap((prev) => ({
            ...prev,
            [conversationId]: (prev[conversationId] ?? []).map((m) =>
              m.id === messageId ? confirmed : m,
            ),
          }));
          return chatResponse.status === 'executed';
        })
        .catch((error) => {
          setMessagesMap((prev) => ({
            ...prev,
            [conversationId]: (prev[conversationId] ?? []).map((m) =>
              m.id === messageId ? toFailedConfirmation(m, error) : m,
            ),
          }));
          return false;
        });
    },
    [activeConversationId],
  );

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      conversations,
      activeConversationId,
      activeConversation,
      messagesMap,
      currentMessages,
      isGenerating,
      isLoadingConversations,
      isLoadingMessages,
      connections,
      isLoadingConnections,
      selectConversation,
      handleNewConversation,
      handleSetDraftConnection,
      handleDeleteConversation,
      handleSendMessage,
      handleExecuteQuery,
    }),
    [
      conversations,
      activeConversationId,
      activeConversation,
      messagesMap,
      currentMessages,
      isGenerating,
      isLoadingConversations,
      isLoadingMessages,
      connections,
      isLoadingConnections,
      selectConversation,
      handleNewConversation,
      handleSetDraftConnection,
      handleDeleteConversation,
      handleSendMessage,
      handleExecuteQuery,
    ],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}
