"""
The values a column may hold reach the model.

Without them it guesses the spelling ('Active' for 'active') and the person
gets an empty answer with nothing to say it is wrong.
"""

import pytest
from sqlalchemy import create_engine, text

from app.ai.context.schema_context import build_schema_context
from app.ai.context.serializer import serialize_schema_context
from app.connectors.base import ConnectionParams
from app.connectors.registry import get_connector
from app.connectors.sqlalchemy_connector import allowed_values
from app.models.database_connection import DatabaseDialect
from app.services.metadata_service import _build_snapshot

TABLE = "allowed_values_check"


def _types(dialect, params):
    connector = get_connector(dialect, ConnectionParams(**params))
    metadata = connector.discover_schema()
    table = next(t for s in metadata.schemas for t in s.tables if t.name == TABLE)
    return {c.name: c.type for c in table.columns}, metadata


class TestPostgreSQL:
    @pytest.fixture
    def described(self, target_db_params):
        engine = create_engine(
            "postgresql+psycopg://{username}:{password}@{host}:{port}/{database}".format(
                **target_db_params
            )
        )
        many = ", ".join(f"'value number {n}'" for n in range(40))
        with engine.begin() as conn:
            conn.execute(text(f"DROP TABLE IF EXISTS {TABLE}"))
            conn.execute(text("DROP TYPE IF EXISTS allowed_mood"))
            conn.execute(text("CREATE TYPE allowed_mood AS ENUM ('calm', 'busy')"))
            conn.execute(
                text(
                    f"""
                    CREATE TABLE {TABLE} (
                        status varchar(20) CHECK (status IN ('active', 'it''s off')),
                        "Mixed Case" text CHECK ("Mixed Case" IN ('p', 'q')),
                        mood allowed_mood,
                        banned text CHECK (banned NOT IN ('x', 'y')),
                        either text CHECK (either IN ('x', 'y') OR length(either) = 9),
                        folded text CHECK (lower(folded) IN ('x', 'y')),
                        level int CHECK (level IN (1, 2)),
                        too_many text CHECK (too_many IN ({many})),
                        free text
                    )
                    """
                )
            )
        yield _types(DatabaseDialect.POSTGRESQL, target_db_params)
        with engine.begin() as conn:
            conn.execute(text(f"DROP TABLE {TABLE}"))
            conn.execute(text("DROP TYPE allowed_mood"))
        engine.dispose()

    def test_values_are_listed_beside_the_type(self, described):
        types, _ = described
        assert types["status"] == "VARCHAR(20) IN ('active', 'it''s off')"
        assert types["Mixed Case"] == "TEXT IN ('p', 'q')"
        assert types["mood"].endswith(" IN ('calm', 'busy')")

    def test_a_rule_that_is_not_a_plain_list_is_left_out(self, described):
        types, _ = described
        for column in ("banned", "either", "folded", "too_many", "free"):
            assert types[column] == "TEXT"
        assert types["level"] == "INTEGER"

    def test_the_model_is_shown_them(self, described):
        from uuid import uuid4

        _, metadata = described
        snapshot = _build_snapshot(uuid4(), 1, "hash", metadata)
        prompt = serialize_schema_context(
            build_schema_context(snapshot, DatabaseDialect.POSTGRESQL)
        )
        assert "status VARCHAR(20) IN ('active', 'it''s off')" in prompt


class TestMySQL:
    def test_values_are_listed_beside_the_type(self, mysql_engine, mysql_target_db_params):
        with mysql_engine.begin() as conn:
            conn.execute(text(f"DROP TABLE IF EXISTS {TABLE}"))
            conn.execute(
                text(
                    f"""
                    CREATE TABLE {TABLE} (
                        status varchar(20) CHECK (status IN ('active', 'it''s off')),
                        mood enum('calm', 'busy'),
                        banned varchar(9) CHECK (banned NOT IN ('x', 'y'))
                    )
                    """
                )
            )
        try:
            types, _ = _types(DatabaseDialect.MYSQL, mysql_target_db_params)
        finally:
            with mysql_engine.begin() as conn:
                conn.execute(text(f"DROP TABLE {TABLE}"))

        assert types["status"] == "VARCHAR(20) IN ('active', 'it''s off')"
        assert types["mood"] == "ENUM IN ('calm', 'busy')"
        assert types["banned"] == "VARCHAR(9)"


def test_a_rule_that_cannot_be_read_does_not_stop_discovery():
    assert allowed_values("a = = ANY ((", "postgres") is None
