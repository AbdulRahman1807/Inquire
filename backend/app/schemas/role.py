from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.permission import PermissionRead


class RoleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=255)
    permission_codes: list[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    description: str | None = Field(default=None, min_length=1, max_length=255)
    permission_codes: list[str] | None = None


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str
    is_system: bool
    permissions: list[PermissionRead]


class TableName(BaseModel):
    schema_name: str
    table_name: str


class TableAccess(BaseModel):
    """The tables a role may use on one connection. ``tables`` is empty when
    ``all_tables`` is set."""

    all_tables: bool = False
    tables: list[TableName] = Field(default_factory=list)
