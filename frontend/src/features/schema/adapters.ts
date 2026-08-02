import type { BackendDatabaseTable, SchemaTable } from '../../types/moduleA'

export function toSchemaTable(backend: BackendDatabaseTable, connectionId: string): SchemaTable {
  const foreignKeyColumns = new Set(backend.foreign_keys.flatMap((fk) => fk.constrained_columns))

  return {
    id: backend.id,
    connectionId,
    schema: backend.schema_name,
    name: backend.name,
    columns: backend.columns.map((column) => ({
      name: column.name,
      type: column.type,
      nullable: column.nullable,
      key: column.is_primary_key ? 'PK' : foreignKeyColumns.has(column.name) ? 'FK' : undefined,
    })),
  }
}
