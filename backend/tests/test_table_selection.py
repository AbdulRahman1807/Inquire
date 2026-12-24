"""Choosing which tables to describe on a large database (app/ai/context/table_selection.py)."""

import pytest

from app.ai.context.schema_context import SchemaContext, TableContext
from app.ai.context.serializer import serialize_schema_context
from app.ai.context.table_selection import MAX_SCHEMA_LENGTH, select_tables


def _table(name, *columns, links=()):
    return TableContext(
        schema_name="public",
        name=name,
        columns=[f"{column} TEXT" for column in columns],
        primary_key=[],
        foreign_keys=[],
        linked=[("public", link) for link in links],
    )


#: Enough unrelated tables that only about a third of them fit.
FILLER = [_table(f"archive_{i:03}", *(f"field_{i}_{n}" for n in range(12))) for i in range(150)]

SHOP = [
    _table("customers", "full_name", "email"),
    _table("sales_orders", "placed_at", "customer_id", links=["customers"]),
    _table("OrderLines", "order_id", "sku", "quantity", links=["sales_orders"]),
    _table("custinvoices", "amount_due"),
    _table("stock_levels", "warehouse", "on_hand"),
]


def _select(question, tables=None, **kwargs):
    context = SchemaContext(dialect="postgresql", tables=tables or FILLER + SHOP)
    return select_tables(context, question, **kwargs)


def _names(context):
    return {table.name for table in context.tables}


def test_a_database_that_fits_is_sent_whole():
    context = SchemaContext(dialect="postgresql", tables=SHOP)
    assert select_tables(context, "anything") is context


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("How many customers do we have?", {"customers"}),
        ("Which warehouse is running low?", {"stock_levels"}),
        ("total quantity per order line", {"OrderLines"}),
        ("unpaid invoices", {"custinvoices"}),
        ("What are we warehousing?", {"stock_levels"}),
        # Joined to a match, though the question never mentions it.
        ("Show the order lines for each sku", {"OrderLines", "sales_orders"}),
        ("what is in archive_149?", {"archive_149"}),
    ],
)
def test_the_tables_a_question_needs_are_kept(question, expected):
    context = _select(question)
    assert expected <= _names(context)
    assert len(context.tables) < len(FILLER)


def test_a_table_everything_points_to_does_not_bring_everything_in():
    crowd = [
        _table(f"log_{i:03}", *(f"field_{n}" for n in range(12)), links=["customers"])
        for i in range(150)
    ]
    chosen = _names(_select("customers and their stock", [*crowd, *SHOP]))
    assert {"customers", "stock_levels"} <= chosen


def test_a_follow_up_uses_the_conversation():
    assert "archive_149" not in _names(_select("and by month?"))
    assert "archive_149" in _names(_select("and by month?", earlier="count the rows in archive_149"))


def test_what_is_left_out_is_named_and_the_prompt_stays_small():
    context = _select("How many customers do we have?")
    assert len(context.tables) + len(context.not_shown) == len(FILLER) + len(SHOP)

    text = serialize_schema_context(context)
    assert all(f" {name}" in text for _, name in context.not_shown)
    assert "Never guess their columns" in text
    assert len(text) < MAX_SCHEMA_LENGTH + 8_000


def test_a_very_long_list_of_names_is_cut():
    many = [_table(f"a_rather_long_table_name_{i:05}", "x") for i in range(5_000)]
    text = serialize_schema_context(_select("anything", many))
    assert " more" in text.splitlines()[-1]
    assert len(text) < MAX_SCHEMA_LENGTH + 8_000


def test_the_best_match_is_sent_even_if_it_is_too_big_alone():
    wide = _table("customers", *(f"attribute_number_{n}" for n in range(1_000)))
    assert "customers" in _names(_select("list the customers", [wide, *FILLER]))
