import type { BackendChatResponse } from '../../types'
import { httpClient } from './httpClient'

export type SendChatMessageInput = {
  connectionId: string
  message: string
  conversationId?: string
}

/**
 * Real backend chat calls. Deliberately low-level: HTTP in, backend shapes
 * out. Mapping to the app's Message/Conversation types belongs in
 * features/workspace/adapters.ts, not here.
 */

async function sendChatMessage(input: SendChatMessageInput): Promise<BackendChatResponse> {
  const response = await httpClient.post<BackendChatResponse>('/ai/chat', {
    connection_id: input.connectionId,
    message: input.message,
    conversation_id: input.conversationId ?? null,
  })
  return response.data
}

async function confirmChatMessage(messageId: string): Promise<BackendChatResponse> {
  const response = await httpClient.post<BackendChatResponse>(`/ai/chat/${messageId}/confirm`)
  return response.data
}

async function getStarterQuestions(connectionId: string): Promise<string[]> {
  const { data } = await httpClient.get<string[]>('/ai/starter-questions', {
    params: { connection_id: connectionId },
  })
  return data
}

export const aiApi = { sendChatMessage, confirmChatMessage, getStarterQuestions }
