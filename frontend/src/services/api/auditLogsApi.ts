import type { BackendAuditLogListResponse } from '../../types/moduleA'
import { httpClient } from './httpClient'

/** Real admin Audit Logs page data. */
async function getAuditLogs(limit = 50, offset = 0): Promise<BackendAuditLogListResponse> {
  const response = await httpClient.get<BackendAuditLogListResponse>('/audit-logs', {
    params: { limit, offset },
  })
  return response.data
}

export const auditLogsApi = { getAuditLogs }
