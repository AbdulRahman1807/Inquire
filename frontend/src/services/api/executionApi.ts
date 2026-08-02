import type { BackendQueryExecutionListResponse } from '../../types/moduleA'
import { httpClient } from './httpClient'

async function getHistory(
  connectionId: string,
  limit = 50,
  offset = 0,
): Promise<BackendQueryExecutionListResponse> {
  const response = await httpClient.get<BackendQueryExecutionListResponse>(
    `/connections/${connectionId}/history`,
    { params: { limit, offset } },
  )
  return response.data
}

export const executionApi = { getHistory }
