import { useCallback, useEffect, useState } from 'react'
import { apiClient } from './client'
import type {
  BackendAuditLogListResponse,
  BackendDatabaseConnection,
  BackendPermission,
  BackendRole,
  BackendUser,
} from '../../types/moduleA'

type ResourceState<T> = {
  data: T
  error: string
  isLoading: boolean
  refetch: () => void
}

function useResource<T>(initialData: T, loader: () => Promise<T>): ResourceState<T> {
  const [data, setData] = useState<T>(initialData)
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    let isMounted = true

    async function load() {
      setIsLoading(true)
      setError('')

      try {
        const nextData = await loader()
        if (isMounted) {
          setData(nextData)
        }
      } catch (nextError) {
        if (isMounted) {
          setError(nextError instanceof Error ? nextError.message : 'Unable to load data.')
        }
      } finally {
        if (isMounted) {
          setIsLoading(false)
        }
      }
    }

    void load()

    return () => {
      isMounted = false
    }
  }, [loader, reloadToken])

  const refetch = useCallback(() => setReloadToken((t) => t + 1), [])

  return { data, error, isLoading, refetch }
}

export function useConnectionsData() {
  return useResource<BackendDatabaseConnection[]>([], apiClient.getConnections)
}

export function useAuditLogData(limit = 50, offset = 0) {
  const loader = useCallback(() => apiClient.getAuditLogs(limit, offset), [limit, offset])
  return useResource<BackendAuditLogListResponse>({ total: 0, limit, offset, items: [] }, loader)
}

export function useUsersData() {
  return useResource<BackendUser[]>([], apiClient.getUsers)
}

export function useRolesData() {
  return useResource<BackendRole[]>([], apiClient.getRoles)
}

export function usePermissionsData() {
  return useResource<BackendPermission[]>([], apiClient.getPermissions)
}

export function useStarterQuestions(connectionId: string | undefined) {
  const loader = useCallback(
    async () => (connectionId ? apiClient.getStarterQuestions(connectionId) : []),
    [connectionId],
  )
  return useResource<string[]>([], loader)
}
