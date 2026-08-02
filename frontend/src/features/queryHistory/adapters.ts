import type { QueryHistoryItem, QueryStatus, QueryType, RiskLevel } from '../../types'
import type { BackendQueryExecution } from '../../types/moduleA'

// Same rule as the chat pipeline's risk derivation (features/workspace/adapters.ts)
// -- the backend has no risk-level concept at all, this is a UI severity judgement
// derived from statement_type. Duplicated rather than imported since the two
// adapters key off slightly different backend statement-type representations.
function deriveRiskLevel(statementType: string): RiskLevel {
  if (statementType === 'SELECT') return 'LOW'
  if (statementType === 'DELETE') return 'HIGH'
  if (statementType === 'DDL') return 'CRITICAL'
  return 'MEDIUM'
}

const KNOWN_QUERY_TYPES: readonly QueryType[] = ['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'DDL']

function toQueryType(statementType: string): QueryType {
  return (KNOWN_QUERY_TYPES as readonly string[]).includes(statementType)
    ? (statementType as QueryType)
    : 'SELECT'
}

function toQueryStatus(status: string): QueryStatus {
  if (status === 'success') return 'completed'
  if (status === 'error' || status === 'timeout') return 'failed'
  return 'executing' // 'pending' -- rare to see in history, execution is still in flight
}

export function toQueryHistoryItem(
  backend: BackendQueryExecution,
  connectionNameById: Map<string, string>,
): QueryHistoryItem {
  return {
    id: backend.id,
    connectionId: backend.connection_id ?? '',
    connectionName: backend.connection_id
      ? connectionNameById.get(backend.connection_id) ?? backend.connection_id
      : 'Unknown',
    sql: backend.sql,
    queryType: toQueryType(backend.statement_type),
    riskLevel: deriveRiskLevel(backend.statement_type),
    status: toQueryStatus(backend.status),
    executedAt: new Date(backend.started_at).toLocaleString(),
    durationMs: backend.duration_ms ?? 0,
    rowsReturned: backend.row_count ?? 0,
    errorMessage: backend.error_message ?? undefined,
  }
}
