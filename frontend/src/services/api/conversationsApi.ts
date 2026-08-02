import type { BackendConversation, BackendConversationDetail } from '../../types'
import { httpClient } from './httpClient'

/**
 * Real backend conversation calls. Deliberately low-level: HTTP in, backend
 * shapes out. Mapping belongs in features/workspace/adapters.ts.
 */

async function listConversations(): Promise<BackendConversation[]> {
  const response = await httpClient.get<BackendConversation[]>('/conversations')
  return response.data
}

async function getConversation(id: string): Promise<BackendConversationDetail> {
  const response = await httpClient.get<BackendConversationDetail>(`/conversations/${id}`)
  return response.data
}

async function deleteConversation(id: string): Promise<void> {
  await httpClient.delete(`/conversations/${id}`)
}

export const conversationsApi = { listConversations, getConversation, deleteConversation }
