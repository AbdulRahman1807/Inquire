from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DatabaseColumnRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    type: str
    nullable: bool
    default: str | None
    is_primary_key: bool


class DatabaseForeignKeyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    table_name: str
    constrained_columns: list[str]
    referred_table: str
    referred_columns: list[str]
    referred_schema: str | None


class DatabaseIndexRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str | None
    columns: list[str]
    unique: bool


class DatabaseViewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str


class DatabaseTableRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    schema_name: str
    columns: list[DatabaseColumnRead]
    foreign_keys: list[DatabaseForeignKeyRead]
    indexes: list[DatabaseIndexRead]


class DatabaseSchemaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    tables: list[DatabaseTableRead]
    views: list[DatabaseViewRead]


class SchemaSnapshotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    connection_id: UUID
    version: int
    schema_hash: str
    created_at: datetime
    schemas: list[DatabaseSchemaRead]
