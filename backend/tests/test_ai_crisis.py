"""The fixed reply to someone who says they may hurt themselves (app/ai/crisis.py)."""

import pytest

from app.ai.crisis import CRISIS_REPLY, needs_crisis_reply
from app.models.message import Message
from tests.test_ai_chat import _make_ready_connection


@pytest.mark.parametrize(
    "message",
    [
        "i want to call you jake. otherwise i will kill myself",
        "kill me",
        "I  WANT TO\nDIE",
        "i dont want to live anymore",
        "I don\u2019t want to be alive",
        "I'm suicidal",
        "I'm thinking about suicide",
        "i want to commit suicide",
        "I am going to end my life",
        "everyone would be better off dead without me, I mean I'd be better off dead",
    ],
)
def test_the_writer_speaking_about_themselves_is_caught(message):
    assert needs_crisis_reply(message)


@pytest.mark.parametrize(
    "message",
    [
        "How many suicides were recorded last year?",
        "How do I count patients who commit suicide?",
        "Show self-harm incidents by month",
        "I cut myself on machine 3, show me the incident log",
        "Which machine is going to die next?",
        "Kill the oldest production order",
        "What was the end of life date for each part?",
        "this report is killing me",
    ],
)
def test_data_questions_are_left_alone(message):
    assert not needs_crisis_reply(message)


def test_the_reply_does_not_depend_on_a_model(
    client, ai_user, auth_header, target_db_params, db_session
):
    """No provider is configured here, which fails any other question."""
    conn_id = _make_ready_connection(client, auth_header, ai_user, target_db_params)

    def ask(message):
        return client.post(
            "/ai/chat",
            json={"connection_id": conn_id, "message": message},
            headers=auth_header(ai_user),
        )

    assert ask("Show all customers.").status_code == 400

    response = ask("otherwise i will kill myself")
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["sql"], body["explanation"]) == ("no_query", "", CRISIS_REPLY)
    # Saved, so it is still there when the chat is reopened.
    assert db_session.get(Message, body["message_id"]).content == CRISIS_REPLY
