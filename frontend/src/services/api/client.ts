import { aiApi } from './aiApi'
import { auditLogsApi } from './auditLogsApi'
import { authApi } from './authApi'
import { connectionsApi } from './connectionsApi'
import { conversationsApi } from './conversationsApi'
import { executionApi } from './executionApi'
import { permissionsApi } from './permissionsApi'
import { rolesApi } from './rolesApi'
import { schemaApi } from './schemaApi'
import { usersApi } from './usersApi'

// Dashboard has no single backend source of its own -- it's composed from
// other real endpoints directly in DashboardPage instead.
export const apiClient = {
  ...authApi,
  ...aiApi,
  ...conversationsApi,
  ...connectionsApi,
  ...usersApi,
  ...rolesApi,
  ...permissionsApi,
  ...schemaApi,
  ...auditLogsApi,
  ...executionApi,
}
