import type { AxiosError } from 'axios'
import { extractErrorMessage } from '../../lib/apiErrors'
import type {
  BackendChatResponse,
  BackendConversation,
  BackendExecutionResponse,
  BackendMessage,
  BackendStatementType,
  Conversation,
  ExecutionResult,
  Message,
  QueryStatus,
  QueryType,
  RiskLevel,
  SQLReviewData,
} from '../../types'

function formatTimestamp(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

// SELECT never needs confirmation (runtime/confirmation.py); INSERT/UPDATE/
// DELETE/DDL always do. DDL (schema-mutating: CREATE/ALTER/DROP/TRUNCATE/
// GRANT/REVOKE) is CRITICAL rather than just HIGH -- it's a different risk
// category from row-level DML: often irreversible, can cascade to dependent
// objects, and in some dialects auto-commits with no rollback. This is a UI
// severity judgement derived from statement_type, not a backend-reported
// field -- the backend has no concept of risk level at all.
export function deriveRiskLevel(statementType: BackendStatementType | null): RiskLevel {
  switch (statementType) {
    case 'SELECT':
      return 'LOW'
    case 'DELETE':
      return 'HIGH'
    case 'DDL':
      return 'CRITICAL'
    default:
      return 'MEDIUM'
  }
}

// Same rule as the backend's runtime/confirmation.py: anything but a read.
export function requiresConfirmation(queryType: QueryType): boolean {
  return queryType !== 'SELECT'
}

// The backend never sets a conversation title. This is a display-only label
// derived from the first message, never persisted, never claimed as real.
export function deriveDisplayTitle(firstMessageText?: string): string {
  if (!firstMessageText || !firstMessageText.trim()) return 'New conversation'
  const trimmed = firstMessageText.trim()
  return trimmed.length > 48 ? `${trimmed.slice(0, 48)}…` : trimmed
}

function bucketGroup(updatedAtIso: string): Conversation['group'] {
  const updated = new Date(updatedAtIso)
  const now = new Date()
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const diffDays = Math.floor((startOfDay(now) - startOfDay(updated)) / 86_400_000)
  if (diffDays <= 0) return 'Today'
  if (diffDays === 1) return 'Yesterday'
  if (diffDays <= 7) return 'Previous 7 Days'
  return 'Older'
}

export function toConversation(backend: BackendConversation, displayTitle?: string): Conversation {
  return {
    id: backend.id,
    connectionId: backend.connection_id,
    title: backend.title ?? displayTitle ?? 'New conversation',
    createdAt: backend.created_at,
    updatedAt: backend.updated_at,
    group: bucketGroup(backend.updated_at),
    // Unknown until the conversation's detail is fetched -- the list
    // endpoint doesn't return a count.
    messageCount: 0,
  }
}

// Reconstructs a past conversation's turns as plain text. The backend only
// persists message content + generated_sql -- the rich SQL review and
// execution result cards only ever exist in a live ChatResponse, so history
// can't show them.
export function toMessage(backend: BackendMessage): Message {
  return {
    id: backend.id,
    conversationId: backend.conversation_id,
    sender: backend.role === 'user' ? 'user' : 'ai',
    text: backend.generated_sql
      ? `${backend.content}\n\nSQL:\n${backend.generated_sql}`
      : backend.content,
    timestamp: formatTimestamp(backend.created_at),
  }
}

export function toExecutionResult(execution: BackendExecutionResponse): ExecutionResult {
  return {
    queryId: execution.execution_id ?? '',
    columns: execution.columns,
    rows: execution.rows,
    executionTimeMs: execution.execution_time_ms ?? 0,
    affectedRows: execution.rows_affected,
    totalCount: execution.rows.length,
  }
}

function toStatus(chat: BackendChatResponse): QueryStatus | undefined {
  switch (chat.status) {
    case 'executed':
      return 'completed'
    case 'confirmation_required':
      return 'awaiting_confirmation'
    case 'no_query':
      return undefined
  }
}

function toSQLReviewData(chat: BackendChatResponse): SQLReviewData | undefined {
  if (chat.status === 'no_query') return undefined
  return {
    sql: chat.sql,
    explanation: chat.sql_explanation,
    // UNKNOWN never reaches this point -- the validator rejects it before a
    // chat response is ever returned. Every other BackendStatementType value
    // maps 1:1 onto QueryType.
    queryType: (chat.statement_type ?? 'SELECT') as QueryType,
    riskLevel: deriveRiskLevel(chat.statement_type),
    // The backend validates and checks permission before it returns either an
    // executed or a confirmation_required response, and refuses with an error
    // otherwise. A later refusal, at confirm time, is toFailedConfirmation.
    validationStatus: 'Passed',
    permissionStatus: 'Allowed',
    preview: chat.preview ?? undefined,
  }
}

// Builds the assistant turn shown live, right after sending a message or
// confirming one. Timestamp is "now" because ChatResponse doesn't carry one.
export function toAssistantMessage(chat: BackendChatResponse): Message {
  return {
    id: chat.message_id,
    conversationId: chat.conversation_id,
    sender: 'ai',
    text:
      chat.explanation ||
      "I wasn't able to generate a SQL query for that -- try rephrasing your question.",
    timestamp: formatTimestamp(new Date().toISOString()),
    status: toStatus(chat),
    sqlReview: toSQLReviewData(chat),
    executionResult: chat.execution ? toExecutionResult(chat.execution) : undefined,
  }
}

// The same turn after confirming it failed. Permission is checked again at
// confirm time, so a 403 here replaces the "Allowed" shown earlier.
export function toFailedConfirmation(message: Message, error: unknown): Message {
  const isRefused = (error as AxiosError)?.response?.status === 403
  return {
    ...message,
    status: 'failed',
    errorMessage: extractErrorMessage(error, 'Could not execute this query.'),
    sqlReview:
      message.sqlReview && isRefused
        ? { ...message.sqlReview, permissionStatus: 'Denied' }
        : message.sqlReview,
  }
}
