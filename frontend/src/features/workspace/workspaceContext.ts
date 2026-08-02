import { createContext } from 'react'
import type { BackendConnectionOption, Conversation, Message } from '../../types'

export type WorkspaceContextValue = {
  conversations: Conversation[]
  activeConversationId: string | null
  activeConversation: Conversation | undefined
  messagesMap: Record<string, Message[]>
  currentMessages: Message[]
  isGenerating: boolean
  isLoadingConversations: boolean
  isLoadingMessages: boolean
  connections: BackendConnectionOption[]
  isLoadingConnections: boolean
  selectConversation: (id: string) => void
  handleNewConversation: () => void
  handleSetDraftConnection: (conversationId: string, connectionId: string) => void
  handleDeleteConversation: (id: string) => void
  handleSendMessage: (userText: string) => void
  handleExecuteQuery: (messageId: string) => void
}

export const WorkspaceContext = createContext<WorkspaceContextValue | null>(null)
