"""Notes on tables, columns and terms: who may write them, and what the model is told."""

import json
import uuid

import pytest

from app.ai.context.schema_context import SchemaContext, TableContext
from app.ai.context.serializer import serialize_schema_context
from app.ai.context.table_selection import select_tables
from tests.grants import grant_tables

TABLE = {"schema_name": "public", "table_name": "customers"}
ORDERS = {"schema_name": "public", "table_name": "orders"}


@pytest.fixture()
def conn_id(client, superuser, auth_header, target_db_params):
    created = client.post(
        "/connections",
        json={"name": f"n-{uuid.uuid4().hex[:8]}", "dialect": "postgresql", **target_db_params},
        headers=auth_header(superuser),
    ).json()["id"]
    client.post(f"/connections/{created}/refresh", headers=auth_header(superuser))
    return created


@pytest.fixture()
def save(client, conn_id, auth_header, superuser):
    def _save(user=None, **note):
        return client.put(
            f"/connections/{conn_id}/notes", json=note, headers=auth_header(user or superuser)
        )

    return _save


@pytest.fixture()
def read(client, conn_id, auth_header, superuser):
    def _read(user=None):
        response = client.get(
            f"/connections/{conn_id}/notes", headers=auth_header(user or superuser)
        )
        assert response.status_code == 200
        return response.json()

    return _read


class TestApi:
    def test_a_note_is_added_replaced_and_removed(self, save, read):
        assert save(**TABLE, note="Also called\n clients.").status_code == 204
        assert save(**TABLE, column_name="email", note="Where invoices go").status_code == 204
        assert save(term="big order", note="Over 1,000 euros").status_code == 204
        assert [n["note"] for n in read()["notes"]] == [
            "Also called clients.",
            "Where invoices go",
            "Over 1,000 euros",
        ]

        save(**TABLE, note="Buyers")
        save(term="big order", note=" ")
        assert [n["note"] for n in read()["notes"]] == ["Buyers", "Where invoices go"]

    @pytest.mark.parametrize(
        ("note", "status"),
        [
            ({"schema_name": "public", "table_name": "nope"}, 400),
            ({**TABLE, "column_name": "nope"}, 400),
            ({}, 422),
            ({"schema_name": "public"}, 422),
            ({"column_name": "email"}, 422),
            ({**TABLE, "term": "both"}, 422),
        ],
    )
    def test_a_note_has_to_be_about_one_thing_that_exists(self, save, read, note, status):
        assert save(**note, note="x").status_code == status
        assert read()["notes"] == []

    def test_a_note_is_at_most_500_characters(self, save):
        assert save(**TABLE, note="x" * 501).status_code == 422

    def test_the_note_on_a_dropped_table_can_be_removed(self, save):
        assert save(schema_name="public", table_name="gone", note="").status_code == 204

    def test_notes_survive_a_refresh(self, client, conn_id, auth_header, superuser, save, read):
        save(**TABLE, note="Buyers")
        client.post(f"/connections/{conn_id}/refresh", headers=auth_header(superuser))
        assert len(read()["notes"]) == 1

    def test_only_the_connection_owner_may_change_notes(self, save, read, make_user, make_role):
        writer = make_user(
            roles=[make_role(permission_codes=["connections:read", "connections:write"])]
        )
        assert save(writer, **TABLE, note="x").status_code == 403
        assert read(writer)["can_edit"] is False
        assert read()["can_edit"] is True

    def test_a_reader_sees_notes_only_on_tables_they_may_use(
        self, conn_id, save, read, make_user, make_role
    ):
        save(**TABLE, note="visible")
        save(**ORDERS, note="hidden")
        save(term="vip", note="everyone")
        reader = make_user(roles=[make_role(permission_codes=["connections:read"])])
        grant_tables(reader, conn_id, ("public", "customers"))
        assert {n["note"] for n in read(reader)["notes"]} == {"visible", "everyone"}


def test_the_model_gets_the_notes_the_person_asking_may_see(
    client, conn_id, save, auth_header, superuser, make_user, make_role, fake_llm_server
):
    save(**TABLE, note="Also called clients.")
    save(**TABLE, column_name="email", note="Where invoices go")
    save(**ORDERS, note="Margins are secret")
    save(term="vip", note="Spent over 1,000 euros")
    client.post(
        "/ai/providers",
        json={
            "name": f"p-{uuid.uuid4().hex[:8]}",
            "provider_type": "openai_compatible",
            "base_url": fake_llm_server["base_url"],
            "model": "m",
            "is_active": True,
        },
        headers=auth_header(superuser),
    )
    person = make_user(roles=[make_role(permission_codes=["ai:chat"])])
    grant_tables(person, conn_id, ("public", "customers"))
    fake_llm_server["state"].response_queue = [json.dumps({"sql": "", "explanation": "x"})]
    fake_llm_server["state"].request_bodies = []

    client.post(
        "/ai/chat",
        json={"connection_id": conn_id, "message": "Who are the VIPs?"},
        headers=auth_header(person),
    )

    prompt = json.dumps(fake_llm_server["state"].request_bodies[0])
    assert "note: Also called clients." in prompt
    assert "note on email: Where invoices go" in prompt
    assert "- vip: Spent over 1,000 euros" in prompt
    assert "Margins are secret" not in prompt


class TestChoosingTables:
    @staticmethod
    def _table(name, **notes):
        return TableContext(
            schema_name="public",
            name=name,
            columns=[f"{name}_field_{n} TEXT" for n in range(12)],
            primary_key=[],
            foreign_keys=[],
            notes=notes,
        )

    def _names(self, tables, question, terms=None):
        filler = [self._table(f"archive_{i:03}") for i in range(150)]
        context = SchemaContext(
            dialect="postgresql", tables=[*filler, *tables], terms=terms or {}
        )
        return {t.name for t in select_tables(context, question).tables}

    def test_a_note_finds_a_table_by_another_name(self):
        question = "Which vendors do we use most?"
        assert "suppliers" not in self._names([self._table("suppliers")], question)
        noted = self._table("suppliers", **{"": "Also called vendors."})
        assert "suppliers" in self._names([noted], question)

    def test_a_term_finds_the_table_its_meaning_names(self):
        tables, question = [self._table("suppliers")], "List the preferred partners"
        assert "suppliers" not in self._names(tables, question)
        assert "suppliers" in self._names(
            tables, question, {"preferred partner": "a row in suppliers rated A"}
        )

    def test_a_long_list_of_terms_is_cut_to_the_ones_asked_about(self):
        terms = {f"term {i:03}": "x" * 100 for i in range(100)} | {"active client": "ordered"}
        context = SchemaContext(
            dialect="postgresql", tables=[self._table("clients")], terms=terms
        )
        assert select_tables(context, "How many active clients?").terms == {
            "active client": "ordered"
        }


def test_without_notes_nothing_is_said_about_them():
    context = SchemaContext(dialect="postgresql", tables=[TestChoosingTables._table("clients")])
    text = serialize_schema_context(context)
    assert "administrator" not in text and "mean" not in text
