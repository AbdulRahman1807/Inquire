from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.database_connection import ConnectionStatus, DatabaseDialect


class DatabaseConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    dialect: DatabaseDialect
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(gt=0, lt=65536)
    database: str = Field(min_length=1, max_length=255)
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1)
    ssl_mode: str | None = None


class DatabaseConnectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    host: str | None = Field(default=None, min_length=1, max_length=255)
    port: int | None = Field(default=None, gt=0, lt=65536)
    database: str | None = Field(default=None, min_length=1, max_length=255)
    username: str | None = Field(default=None, min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=1)
    ssl_mode: str | None = None


class DatabaseConnectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    dialect: DatabaseDialect
    host: str
    port: int
    database: str
    username: str
    ssl_mode: str | None
    status: ConnectionStatus
    last_tested_at: datetime | None
    last_synced_at: datetime | None
    last_error: str | None
    owner_id: UUID | None
    created_at: datetime
    updated_at: datetime
    # encrypted_password is intentionally excluded -- never returned by any API.


class ConnectionTestResponse(BaseModel):
    success: bool
    message: str
    dialect: str | None = None
    driver: str | None = None
    server_version: str | None = None
    latency_ms: float | None = None
