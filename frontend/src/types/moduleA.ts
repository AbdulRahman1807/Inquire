export type UserRole = 'Platform Admin' | 'Database Admin' | 'Auditor' | 'Analyst'

export type Permission =
  | 'dashboard:read'
  | 'connections:manage'
  | 'schema:read'
  | 'audit:read'
  | 'users:manage'
  | 'roles:manage'

export type AppUser = {
  id: string
  name: string
  email: string
  role: UserRole
  status: 'Active' | 'Invited' | 'Suspended'
  lastActive: string
  // Real, flattened permission codes across all of the user's roles (e.g.
  // "connections:read") -- used to gate nav/routes by what this specific
  // user can actually do, not just whether they're logged in.
  permissions: string[]
  isSuperuser: boolean
}

export type RoleDefinition = {
  id: string
  // Loosened from UserRole -- real role names are free-form (e.g. the
  // "plant_floor_viewer"/"engineer" presets), not limited to the mock's 4.
  name: string
  description: string
  users: number
  // Loosened from Permission -- the real permission set is ~25 codes across
  // ai/conversations/connections/execution/users/roles, not the mock's 6.
  permissions: string[]
  isSystem: boolean
}

// The admin Users list needs to show every role a real user has (a user can
// hold multiple), which doesn't fit AppUser's single closed `role: UserRole`
// -- that type stays untouched since it's load-bearing for the real logged
// -in session display in Topbar.tsx. This is a separate, admin-list-only shape.
export type ManagedUser = {
  id: string
  email: string
  name: string
  isActive: boolean
  // No "member since"/"last active" field -- UserRead doesn't expose
  // created_at, and there's no last-login tracking on the User model at all.
  roles: { id: string; name: string }[]
}

export type DatabaseConnection = {
  id: string
  name: string
  // Real values: 'postgresql' | 'mysql' | 'mssql' | 'oracle' (see
  // BackendDatabaseDialect). Loosened from a closed mock union since real
  // dialects don't match the mock's Postgres/MySQL/Snowflake/BigQuery set.
  engine: string
  host: string
  // Real values: 'untested' | 'connected' | 'failed' (see
  // BackendConnectionStatus) -- semantically different from the mock's
  // Connected/Needs attention/Syncing.
  status: string
  owner: string
  lastSync: string
}

export type SchemaColumn = {
  name: string
  type: string
  nullable: boolean
  key?: 'PK' | 'FK'
}

export type SchemaTable = {
  id: string
  connectionId: string
  schema: string
  name: string
  // No backend equivalent -- schema snapshots capture structure, not row
  // counts. Dropped rather than fabricated.
  columns: SchemaColumn[]
}

export type AuditLog = {
  id: string
  eventType: string
  // Resolved from actor_id against the Users list, or "System" when null
  // (some events, like validation failures, have no acting user).
  actorLabel: string
  resourceId: string | null
  metadata: Record<string, unknown>
  createdAt: string
  // No severity or IP address -- neither field exists on the backend
  // AuditLog model. Dropped rather than fabricated.
}

export type DashboardMetric = {
  label: string
  value: string
  change: string
  tone: 'good' | 'neutral' | 'warning'
}

export type AuthSession = {
  token: string
  user: AppUser
}

// ---------------------------------------------------------------------------
// Backend response shapes (the real API, not the mock).
//
// These mirror app/schemas/{auth,user,role,permission}.py exactly. Nothing
// downstream should consume these directly -- `features/auth/adapters.ts`
// maps them onto the app-facing types above, which is what the rest of the
// UI (still mock-backed today) already expects.
// ---------------------------------------------------------------------------

export type TableName = {
  schema_name: string
  table_name: string
}

/** The tables a role may use on one connection. */
export type TableAccess = {
  all_tables: boolean
  tables: TableName[]
}

export type BackendPermission = {
  id: string
  code: string
  description: string
}

export type BackendRole = {
  id: string
  name: string
  description: string
  is_system: boolean
  permissions: BackendPermission[]
}

export type BackendUser = {
  id: string
  email: string
  full_name: string
  is_active: boolean
  is_superuser: boolean
  roles: BackendRole[]
}

export type BackendToken = {
  access_token: string
  token_type: string
}

// Mirrors app/schemas/database_connection.py exactly.
export type BackendDatabaseDialect = 'postgresql' | 'mysql' | 'mssql' | 'oracle'
export type BackendConnectionStatus = 'untested' | 'connected' | 'failed'

export type BackendDatabaseConnection = {
  id: string
  name: string
  dialect: BackendDatabaseDialect
  host: string
  port: number
  database: string
  username: string
  ssl_mode: string | null
  status: BackendConnectionStatus
  last_tested_at: string | null
  last_synced_at: string | null
  last_error: string | null
  owner_id: string | null
  created_at: string
  updated_at: string
}

export type ConnectionFormInput = {
  name: string
  dialect: BackendDatabaseDialect
  host: string
  port: number
  database: string
  username: string
  password: string
  ssl_mode: string | null
}

export type BackendConnectionTestResponse = {
  success: boolean
  message: string
  dialect: string | null
  driver: string | null
  server_version: string | null
  latency_ms: number | null
}

// Mirrors app/schemas/schema_snapshot.py's DatabaseTableRead exactly.
export type BackendDatabaseColumn = {
  name: string
  type: string
  nullable: boolean
  default: string | null
  is_primary_key: boolean
}

export type BackendDatabaseForeignKey = {
  table_name: string
  constrained_columns: string[]
  referred_table: string
  referred_columns: string[]
  referred_schema: string | null
}

export type BackendDatabaseIndex = {
  name: string | null
  columns: string[]
  unique: boolean
}

export type BackendDatabaseTable = {
  id: string
  name: string
  schema_name: string
  columns: BackendDatabaseColumn[]
  foreign_keys: BackendDatabaseForeignKey[]
  indexes: BackendDatabaseIndex[]
}

// Mirrors app/schemas/schema_note.py. The fields that don't apply are empty.
export type SchemaNote = {
  schema_name: string
  table_name: string
  column_name: string
  term: string
  note: string
}

export type SchemaNotes = {
  can_edit: boolean
  notes: SchemaNote[]
}

// Mirrors app/schemas/audit_log.py exactly.
export type BackendAuditLog = {
  id: string
  event_type: string
  actor_id: string | null
  resource_id: string | null
  event_metadata: Record<string, unknown>
  created_at: string
}

export type BackendAuditLogListResponse = {
  total: number
  limit: number
  offset: number
  items: BackendAuditLog[]
}

// Mirrors app/schemas/execution.py's QueryExecutionRead exactly.
export type BackendQueryExecution = {
  id: string
  connection_id: string | null
  executed_by_id: string | null
  message_id: string | null
  sql: string
  statement_type: string
  status: string
  started_at: string
  finished_at: string | null
  duration_ms: number | null
  row_count: number | null
  error_message: string | null
  db_dialect: string | null
  validation_result: Record<string, unknown>
  permission_snapshot: string[]
  created_at: string
}

export type BackendQueryExecutionListResponse = {
  total: number
  limit: number
  offset: number
  items: BackendQueryExecution[]
}
