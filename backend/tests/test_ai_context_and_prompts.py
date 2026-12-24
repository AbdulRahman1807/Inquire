"""Unit tests for the Context Builder, Prompt Builder, and response parser -- all pure functions, no DB needed."""

import pytest

from app.ai.context.conversation_context import build_conversation_context
from app.ai.context.schema_context import SchemaContext, TableContext, build_schema_context
from app.ai.context.serializer import serialize_conversation_context, serialize_schema_context
from app.ai.generation.response_parser import ResponseParseError, parse_llm_response
from app.ai.prompts.prompt_builder import build_prompt
from app.models.database_connection import DatabaseDialect
from app.models.message import Message, MessageRole
from app.models.schema_snapshot import (
    DatabaseColumn,
    DatabaseForeignKey,
    DatabaseSchema,
    DatabaseTable,
    DatabaseView,
    SchemaSnapshot,
)


def test_a_view_is_described_as_one():
    snapshot = _make_snapshot()
    view = DatabaseTable(name="recent_orders")
    view.columns = [DatabaseColumn(name="id", type="INTEGER", nullable=True)]
    snapshot.schemas[0].tables.append(view)

    text = serialize_schema_context(build_schema_context(snapshot, DatabaseDialect.POSTGRESQL))

    assert "- public.recent_orders (id INTEGER)\n  a view: read from it, never change it" in text
    assert text.count("a view:") == 1


def _make_snapshot() -> SchemaSnapshot:
    snapshot = SchemaSnapshot(version=1, schema_hash="x" * 64)
    schema = DatabaseSchema(name="public")

    customers = DatabaseTable(name="customers")
    customers.columns = [
        DatabaseColumn(name="id", type="INTEGER", nullable=False, is_primary_key=True),
        DatabaseColumn(name="email", type="VARCHAR", nullable=False),
    ]

    orders = DatabaseTable(name="orders")
    orders.columns = [
        DatabaseColumn(name="id", type="INTEGER", nullable=False, is_primary_key=True),
        DatabaseColumn(name="customer_id", type="INTEGER", nullable=True),
    ]
    orders.foreign_keys = [
        DatabaseForeignKey(constrained_columns=["customer_id"], referred_table="customers", referred_columns=["id"])
    ]

    schema.tables = [customers, orders]
    schema.views = [DatabaseView(name="recent_orders")]
    snapshot.schemas = [schema]
    return snapshot


class TestSchemaContext:
    def test_builds_tables_columns_pk_and_fk(self):
        context = build_schema_context(_make_snapshot(), DatabaseDialect.POSTGRESQL)

        assert context.dialect == "postgresql"
        names = {t.name for t in context.tables}
        assert names == {"customers", "orders"}

        orders = next(t for t in context.tables if t.name == "orders")
        assert orders.schema_name == "public"
        assert orders.primary_key == ["id"]
        assert orders.foreign_keys == ["(customer_id) -> customers(id)"]

        customers = next(t for t in context.tables if t.name == "customers")
        assert customers.primary_key == ["id"]
        assert any("email" in c for c in customers.columns)

    def test_not_null_columns_are_marked(self):
        context = build_schema_context(_make_snapshot(), DatabaseDialect.POSTGRESQL)
        customers = next(t for t in context.tables if t.name == "customers")
        assert any(c.endswith("NOT NULL") for c in customers.columns if c.startswith("email"))


    def test_tables_the_person_may_not_use_are_left_out(self):
        context = build_schema_context(
            _make_snapshot(), DatabaseDialect.POSTGRESQL, allowed={("public", "orders")}
        )
        text = serialize_schema_context(context)
        assert "public.orders" in text
        # Not even as the target of a foreign key.
        assert "customers" not in text
        assert "may not have access" in text

    def test_nothing_is_said_about_access_when_nothing_was_left_out(self):
        both = {("public", "orders"), ("public", "customers")}
        for allowed in (None, both):
            context = build_schema_context(
                _make_snapshot(), DatabaseDialect.POSTGRESQL, allowed=allowed
            )
            text = serialize_schema_context(context)
            assert "(customer_id) -> customers(id)" in text
            assert "access" not in text


class TestSerializer:
    def test_serialize_schema_context_includes_tables_pk_fk(self):
        context = build_schema_context(_make_snapshot(), DatabaseDialect.POSTGRESQL)
        text = serialize_schema_context(context)

        assert "public.customers" in text
        assert "public.orders" in text
        assert "primary key: id" in text
        assert "foreign key: (customer_id) -> customers(id)" in text

    def test_serialize_empty_schema_context_says_no_tables(self):
        text = serialize_schema_context(SchemaContext(dialect="postgresql", tables=[]))
        assert "No tables discovered" in text

    def test_serialize_conversation_context_empty_is_blank(self):
        from app.ai.context.conversation_context import ConversationContext

        assert serialize_conversation_context(ConversationContext()) == ""

    def test_serialize_conversation_context_renders_turns_in_order(self):
        messages = [
            Message(role=MessageRole.USER, content="first question"),
            Message(role=MessageRole.ASSISTANT, content="first answer"),
        ]
        context = build_conversation_context(messages)
        text = serialize_conversation_context(context)

        assert text.index("first question") < text.index("first answer")


class TestConversationContext:
    def test_truncates_to_max_messages_keeping_most_recent(self):
        messages = [Message(role=MessageRole.USER, content=f"msg-{i}") for i in range(15)]
        context = build_conversation_context(messages, max_messages=3)

        assert len(context.turns) == 3
        assert [t.content for t in context.turns] == ["msg-12", "msg-13", "msg-14"]

    def test_empty_history_produces_empty_context(self):
        context = build_conversation_context([])
        assert context.turns == []


class TestPromptBuilder:
    def test_prompt_contains_dialect_schema_question_and_examples(self):
        schema_context = build_schema_context(_make_snapshot(), DatabaseDialect.POSTGRESQL)
        from app.ai.context.conversation_context import ConversationContext

        prompt = build_prompt(
            schema_context=schema_context,
            conversation_context=ConversationContext(),
            question="How many orders are there?",
        )

        assert "postgresql" in prompt.system
        assert "sql" in prompt.system.lower()
        assert "public.orders" in prompt.user
        assert "Examples:" in prompt.user
        assert "How many orders are there?" in prompt.user

    def test_prompt_includes_conversation_history_when_present(self):
        schema_context = build_schema_context(_make_snapshot(), DatabaseDialect.POSTGRESQL)
        history = build_conversation_context(
            [Message(role=MessageRole.USER, content="earlier question, verbatim marker")]
        )

        prompt = build_prompt(schema_context=schema_context, conversation_context=history, question="follow up")

        assert "earlier question, verbatim marker" in prompt.user

    def test_question_appears_exactly_once_not_duplicated_via_history(self):
        schema_context = build_schema_context(_make_snapshot(), DatabaseDialect.POSTGRESQL)
        from app.ai.context.conversation_context import ConversationContext

        prompt = build_prompt(
            schema_context=schema_context,
            conversation_context=ConversationContext(),
            question="unique-marker-xyz",
        )
        assert prompt.user.count("unique-marker-xyz") == 1

    def test_prompt_says_who_it_is_and_what_to_do_without_a_data_question(self):
        """How well a model follows this needs a real model; see evals/."""
        from app.ai.context.conversation_context import ConversationContext

        prompt = build_prompt(
            schema_context=build_schema_context(_make_snapshot(), DatabaseDialect.POSTGRESQL),
            conversation_context=ConversationContext(),
            question="what's your name?",
        )
        assert "Your name is Inquire" in prompt.system
        assert "When the message is not a request about the data" in prompt.system
        # Every example, small talk included, has to show the reply format.
        answers = [line[3:] for line in prompt.user.splitlines() if line.startswith("A: ")]
        assert len(answers) == 5
        assert all(parse_llm_response(answer).answer for answer in answers)


class TestResponseParser:
    def test_parses_plain_json(self):
        result = parse_llm_response(
            '{"answer": "Your orders.", "sql": "SELECT 1;", "sql_explanation": "Selects a literal."}'
        )
        assert result.sql == "SELECT 1;"
        assert result.answer == "Your orders."
        assert result.sql_explanation == "Selects a literal."

    def test_the_two_explanations_are_kept_apart(self):
        """
        They are written for different readers: `answer` for the person who
        asked and does not read SQL, `sql_explanation` for whoever checks the
        query. Collapsing them is the bug this contract exists to prevent.
        """
        result = parse_llm_response(
            '{"answer": "Your five newest orders.", "sql": "SELECT 1;",'
            ' "sql_explanation": "Orders sorted by created_at descending, limit 5."}'
        )
        assert result.answer != result.sql_explanation
        assert "created_at" not in result.answer

    def test_strips_markdown_code_fences(self):
        result = parse_llm_response(
            '```json\n{"answer": "a", "sql": "SELECT 1;", "sql_explanation": "b"}\n```'
        )
        assert result.sql == "SELECT 1;"

    def test_empty_sql_is_a_valid_outcome_not_an_error(self):
        result = parse_llm_response(
            '{"answer": "This database has no weather records.", "sql": "", "sql_explanation": ""}'
        )
        assert result.sql == ""
        assert result.answer == "This database has no weather records."

    def test_a_model_that_only_sends_the_old_field_still_works(self):
        """
        Weaker models ignore half an instruction. Falling back to the single
        `explanation` field keeps them usable rather than turning a
        partially-followed format into a 502 -- accepting that what reaches
        the chat is SQL narration, which is the degraded case, not the goal.
        """
        result = parse_llm_response('{"sql": "SELECT 1;", "explanation": "Counts rows."}')
        assert result.sql == "SELECT 1;"
        assert result.answer == "Counts rows."
        assert result.sql_explanation == "Counts rows."

    def test_missing_answer_and_explanation_raises(self):
        with pytest.raises(ResponseParseError):
            parse_llm_response('{"sql": "SELECT 1;"}')

    def test_a_plain_words_reply_is_the_answer_and_never_sql(self):
        result = parse_llm_response("I can only help with questions about this data.")
        assert result.answer == "I can only help with questions about this data."
        assert result.sql == ""

    @pytest.mark.parametrize(
        "raw",
        [
            '{"answer": "Your orders.", "sql": "SELECT',
            "DELETE FROM customers",
            "Here you go:\n```sql\nSELECT 1\n```",
            "",
            None,
        ],
    )
    def test_a_broken_reply_raises(self, raw):
        with pytest.raises(ResponseParseError):
            parse_llm_response(raw)

    def test_missing_sql_key_raises(self):
        with pytest.raises(ResponseParseError):
            parse_llm_response('{"explanation": "test"}')

    def test_missing_explanation_key_raises(self):
        with pytest.raises(ResponseParseError):
            parse_llm_response('{"sql": "SELECT 1;"}')

    def test_non_string_values_raise(self):
        with pytest.raises(ResponseParseError):
            parse_llm_response('{"sql": 123, "explanation": "test"}')
