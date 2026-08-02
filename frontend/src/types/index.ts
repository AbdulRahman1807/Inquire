export type QueryStatus = 
  | 'generating'
  | 'validating'
  | 'blocked'
  | 'awaiting_confirmation'
  | 'executing'
  | 'completed'
  | 'failed';

export type RiskLevel = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';

export type QueryType = 'SELECT' | 'INSERT' | 'UPDATE' | 'DELETE' | 'DDL';

export type ValidationStatus = 'Passed' | 'Warnings' | 'Failed';

export type PermissionStatus = 'Allowed' | 'Denied' | 'Needs Approval';

export interface ExecutionResult {
  queryId: string;
  columns: string[];
  rows: Record<string, unknown>[];
  executionTimeMs: number;
  affectedRows: number;
  totalCount: number;
}

export interface SQLReviewData {
  sql: string;
  explanation: string;
  queryType: QueryType;
  tablesUsed?: string[];
  riskLevel: RiskLevel;
  validationStatus: ValidationStatus;
  validationDetails?: string[];
  permissionStatus: PermissionStatus;
  // What the statement would actually change. This is the one thing in the
  // confirmation dialog a user who can't read SQL is able to evaluate, so it
  // is shown more prominently than the SQL itself.
  preview?: BackendWritePreview;
}

export interface Message {
  id: string;
  conversationId: string;
  sender: 'user' | 'ai';
  text: string;
  timestamp: string;
  status?: QueryStatus;
  sqlReview?: SQLReviewData;
  executionResult?: ExecutionResult;
  errorMessage?: string;
}

export interface Conversation {
  id: string;
  connectionId: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  group: 'Today' | 'Yesterday' | 'Previous 7 Days' | 'Older';
  messageCount: number;
  pinned?: boolean;
  /** True until the first message is sent and the backend assigns a real id. */
  isDraft?: boolean;
}

export interface QueryHistoryItem {
  id: string;
  connectionId: string;
  connectionName: string;
  sql: string;
  queryType: QueryType;
  riskLevel: RiskLevel;
  status: QueryStatus;
  executedAt: string;
  durationMs: number;
  rowsReturned: number;
  errorMessage?: string;
  // No naturalLanguage/tablesUsed/saved/explanation -- none of these exist
  // on the backend QueryExecutionRead record. Bookmarking in particular has
  // zero backend support (no column, no endpoint) so it's dropped entirely
  // rather than faked with state that doesn't persist anywhere real.
}

export type ToastType = 'success' | 'error' | 'info' | 'warning';

export interface Toast {
  id: string;
  type: ToastType;
  title: string;
  message?: string;
  duration?: number;
}

// ---------------------------------------------------------------------------
// Backend response shapes (the real API, not the mock).
//
// These mirror app/schemas/{chat,conversation,message,execution,
// database_connection}.py exactly. Nothing downstream should consume these
// directly -- features/workspace/adapters.ts maps them onto the app-facing
// types above.
// ---------------------------------------------------------------------------

export type BackendStatementType = 'SELECT' | 'INSERT' | 'UPDATE' | 'DELETE' | 'DDL' | 'UNKNOWN';

export type BackendExecutionResponse = {
  success: boolean
  execution_id: string | null
  execution_time_ms: number | null
  rows_affected: number
  columns: string[]
  rows: Record<string, unknown>[]
  truncated: boolean
  error: string | null
}

// What a write would do, measured by the backend running it in a
// transaction and rolling it back. Set only when confirmation is required.
// `rows_affected` being null never means zero -- check `counted` first.
export type BackendWritePreview = {
  counted: boolean
  rows_affected: number | null
  target_table: string | null
  error: string | null
  unavailable_reason: string | null
  summary: string
}

export type BackendChatResponse = {
  conversation_id: string
  message_id: string
  sql: string
  /**
   * The reply to show the person who asked, in the words of their question.
   * Never a description of the SQL -- someone using this product is doing so
   * because they do not read SQL.
   */
  explanation: string
  /** What the SQL does. Belongs beside the SQL, not at the top of the answer. */
  sql_explanation: string
  provider: string
  status: 'executed' | 'confirmation_required' | 'no_query'
  statement_type: BackendStatementType | null
  execution: BackendExecutionResponse | null
  preview: BackendWritePreview | null
  /**
   * Non-zero when the database rejected the first statement and the model
   * was given the error to correct it. `sql` and `message_id` above are then
   * the correction; `original_sql` is what failed.
   */
  repair_attempts: number
  original_sql: string | null
}

export type BackendMessage = {
  id: string
  conversation_id: string
  role: 'user' | 'assistant'
  content: string
  generated_sql: string | null
  created_at: string
}

export type BackendConversation = {
  id: string
  user_id: string
  connection_id: string
  title: string | null
  created_at: string
  updated_at: string
}

export type BackendConversationDetail = BackendConversation & {
  messages: BackendMessage[]
}

export type BackendConnectionOption = {
  id: string
  name: string
  dialect: 'postgresql' | 'mysql' | 'mssql' | 'oracle'
}
