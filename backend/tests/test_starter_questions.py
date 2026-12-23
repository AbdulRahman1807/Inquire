"""The questions suggested on an empty chat (app/services/starter_questions.py)."""

from app.models.schema_snapshot import DatabaseColumn, DatabaseForeignKey, DatabaseTable
from app.services.starter_questions import build_starter_questions


def _table(name, links=(), /, **columns):
    table = DatabaseTable(name=name)
    table.columns = [DatabaseColumn(name=c, type=t, nullable=True) for c, t in columns.items()]
    table.foreign_keys = [
        DatabaseForeignKey(constrained_columns=["x"], referred_table=to, referred_columns=["id"])
        for to in links
    ]
    return table


def test_a_shop():
    tables = [
        _table("alembic_version", version_num="VARCHAR(32)"),
        _table("customers", created_at="TIMESTAMP", name="TEXT"),
        _table("orders", ["customers"], status="VARCHAR(9) IN ('open', 'sent')", total="NUMERIC"),
        _table("order_items", ["orders", "products"], quantity="INTEGER"),
        _table("products", name="TEXT"),
    ]
    assert build_starter_questions(tables) == [
        "How many orders are there for each status?",
        "Show the 10 most recent customers",
        "How many order items are there?",
        "How many products are there?",
    ]


def test_names_read_well_whatever_the_style():
    def only(name, /, **columns):
        return build_starter_questions([_table(name, **columns)])

    assert only("PatientVisits") == ["How many patient visits are there?"]
    assert only("customer") == ["How many records are in customer?"]
    assert only("address") == ["How many records are in address?"]
    assert only("visit_log", seen_at="DATETIME", kind="ENUM IN ('a', 'b')") == [
        "How many records in visit log are there for each kind?",
        "Show the 10 most recent records in visit log",
        "How many records are in visit log?",
    ]


def test_no_tables_means_no_questions():
    assert build_starter_questions([]) == []
