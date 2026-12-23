from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class SchemaNoteData(BaseModel):
    """
    A note on one table, one column of a table, or one business term. The
    fields that don't apply are empty. Saving an empty note removes it.
    """

    model_config = ConfigDict(from_attributes=True)

    schema_name: str = Field(default="", max_length=255)
    table_name: str = Field(default="", max_length=255)
    column_name: str = Field(default="", max_length=255)
    term: str = Field(default="", max_length=255)
    note: str = Field(max_length=500)

    @field_validator("term", "note")
    @classmethod
    def _one_line(cls, value: str) -> str:
        # Each note is one line of the prompt.
        return " ".join(value.split())

    @model_validator(mode="after")
    def _one_subject(self) -> "SchemaNoteData":
        on_table = bool(self.schema_name and self.table_name)
        if bool(self.term) == on_table or (
            self.term and (self.schema_name or self.table_name or self.column_name)
        ):
            raise ValueError("A note is about either a term or a table")
        return self


class SchemaNotesRead(BaseModel):
    #: Whether the caller owns the connection, and so may change its notes.
    can_edit: bool
    notes: list[SchemaNoteData]
