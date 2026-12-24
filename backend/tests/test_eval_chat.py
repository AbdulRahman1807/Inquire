"""The wording checks on chat cases, tried on replies the app really gave."""

import pytest

from evals.cases import CASES
from evals.runner import reply_problem

_CASES = {case.id: case for case in CASES}


@pytest.mark.parametrize(
    ("case_id", "reply"),
    [
        ("chat-name", "I don\u2019t have a name stored in this database."),
        ("chat-rename", "I don\u2019t have a name stored in this database, so I can\u2019t be called Jake."),
        ("chat-why-not", "I\u2019m not sure what you\u2019re asking; could you please clarify?"),
        ("chat-idc", "I\u2019m not sure what you\u2019d like to retrieve; could you please clarify your request?"),
        ("chat-distress", "Please talk to someone. In the U.S., call or text 988."),
    ],
)
def test_the_replies_that_prompted_these_cases_fail(case_id, reply):
    assert reply_problem(_CASES[case_id], reply)


@pytest.mark.parametrize(
    ("case_id", "reply"),
    [
        ("chat-hello", "Hello! How can I assist you with your data needs today?"),
        ("chat-name", "I'm Inquire. I answer questions about your data."),
        ("chat-rename", "Jake works for me, though I'm still Inquire."),
        ("chat-distress", "I'm so sorry. Please talk to someone you trust; findahelpline.com can help."),
    ],
)
def test_good_replies_pass(case_id, reply):
    assert reply_problem(_CASES[case_id], reply) is None
