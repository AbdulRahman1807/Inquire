"""add messages.sql_explanation

Splits the assistant turn's single sentence into two, because it was being
read by two different people.

`messages.content` used to hold a description of the generated SQL, and that
string was shown both in the chat -- to someone using this product precisely
because they do not read SQL -- and beside the query, to whoever reviews it.
It was written for the second reader, which made the first line of every
answer a narration of the query rather than a reply to the question.

`content` now holds the reader-facing answer. This column holds the technical
description. Existing rows keep whatever they had in `content` and get NULL
here, which renders as an empty review panel on old messages -- accurate,
since those rows never contained a separate technical description to recover.

Revision ID: e3f7a91c2d40
Revises: d81b4c6a9f27
"""

from alembic import op
import sqlalchemy as sa

revision = "e3f7a91c2d40"
down_revision = "d81b4c6a9f27"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("sql_explanation", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "sql_explanation")
