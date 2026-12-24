from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from app.ai.crisis import CRISIS_REPLY, needs_crisis_reply
from app.ai.generation.sql_generator import generate_sql
from app.ai.providers.openai_compatible import LLMProviderCallError
from app.ai.generation.response_parser import ResponseParseError
from app.models.conversation import Conversation
from app.models.user import User
from app.services.context_service import ContextService
from app.services.conversation_service import ConversationService
from app.services.database_connection_service import DatabaseConnectionService
from app.services.exceptions import (
    GENERATION_FAILED_REPLY,
    ConversationConnectionMismatchError,
    SQLGenerationFailedError,
)
from app.services.llm_service import LLMService
from app.services.prompt_service import PromptService

if TYPE_CHECKING:
    from app.schemas.execution import ExecutionResponse, WritePreview


@dataclass
class ChatResult:
    conversation_id: UUID
    message_id: UUID
    sql: str
    #: The reply shown in the conversation, written for someone who does not
    #: read SQL. Never a description of the query -- see sql_explanation.
    explanation: str
    provider: str
    #: What the SQL does, shown beside the SQL for whoever reviews it.
    sql_explanation: str = ''
    # Populated by OrchestrationService, which wraps this service to add
    # validation/execution on top of plain generation -- left at these
    # defaults for callers (like tests) that only care about generation.
    status: str = "generated"
    statement_type: str | None = None
    execution: "ExecutionResponse | None" = None
    # Set only when status == "confirmation_required": what the statement
    # would change, so the person confirming has something reviewable that
    # isn't SQL.
    preview: "WritePreview | None" = None
    # Non-zero when the database rejected the first statement and the model
    # was given the error to correct it. `sql`/`message_id` above are then
    # the corrected attempt, and original_sql is what failed -- surfaced
    # rather than hidden, because a query that needed a second try is worth
    # a closer look at the answer it produced.
    repair_attempts: int = 0
    original_sql: str | None = None


@dataclass
class RepairResult:
    """
    A corrected statement, persisted as its own assistant turn.

    Deliberately not a ChatResult: a repair has no status, no preview and no
    execution of its own -- OrchestrationService owns all of that and folds
    these fields into the ChatResult it is already holding.
    """

    message_id: UUID
    sql: str
    explanation: str
    provider: str
    sql_explanation: str = ''


class SQLGenerationService:
    """
    Top-level orchestrator for the whole /ai/chat pipeline:

        Natural language -> Conversation -> Context -> Prompt -> LLM
            -> Generate SQL -> Persist Conversation + SQL -> Return response

    Execution is explicitly out of scope -- this only ever produces and
    persists SQL, never runs it.
    """

    def __init__(
        self,
        conversation_service: ConversationService,
        context_service: ContextService,
        prompt_service: PromptService,
        llm_service: LLMService,
        database_connection_service: DatabaseConnectionService,
    ) -> None:
        self.conversation_service = conversation_service
        self.context_service = context_service
        self.prompt_service = prompt_service
        self.llm_service = llm_service
        self.database_connection_service = database_connection_service

    def chat(
        self,
        *,
        connection_id: UUID,
        message: str,
        conversation_id: UUID | None,
        current_user: User,
    ) -> ChatResult:
        # Authorizes ownership of the connection (owner or superuser).
        connection = self.database_connection_service.get_connection(
            connection_id, current_user=current_user
        )

        conversation = self._resolve_conversation(
            connection_id=connection_id, conversation_id=conversation_id, current_user=current_user
        )

        # Built from messages *before* this turn -- the current question is
        # passed separately, so it isn't duplicated in the prompt.
        conversation_context = self.context_service.build_conversation_context(conversation.id)

        self.conversation_service.add_user_message(conversation, content=message)

        # Before the schema and provider are looked up, so a failure in
        # either can't leave this message without a reply.
        if needs_crisis_reply(message):
            assistant_message = self.conversation_service.add_assistant_message(
                conversation, content=CRISIS_REPLY, generated_sql=None
            )
            return ChatResult(
                conversation_id=conversation.id,
                message_id=assistant_message.id,
                sql="",
                explanation=CRISIS_REPLY,
                provider="",
            )

        schema_context = self.context_service.build_schema_context(
            connection,
            current_user,
            question=message,
            earlier=" ".join(turn.content for turn in conversation_context.turns[-4:]),
        )
        prompt = self.prompt_service.build(
            schema_context=schema_context,
            conversation_context=conversation_context,
            question=message,
        )

        provider_row, runtime_provider = self.llm_service.get_active_runtime_provider()

        try:
            result = generate_sql(runtime_provider, prompt)
        except (LLMProviderCallError, ResponseParseError) as exc:
            # Saved too, or the question looks unanswered when the chat is reopened.
            self.conversation_service.add_assistant_message(
                conversation, content=GENERATION_FAILED_REPLY, generated_sql=None
            )
            raise SQLGenerationFailedError(str(exc)) from exc

        answer = str(result.metadata.get('answer') or result.explanation or '')

        assistant_message = self.conversation_service.add_assistant_message(
            conversation,
            content=answer,
            generated_sql=result.sql,
            sql_explanation=result.explanation,
        )

        return ChatResult(
            conversation_id=conversation.id,
            message_id=assistant_message.id,
            sql=result.sql,
            explanation=answer,
            provider=provider_row.model,
            sql_explanation=result.explanation or '',
        )

    def repair(
        self,
        *,
        connection_id: UUID,
        conversation_id: UUID,
        question: str,
        failed_sql: str,
        db_error: str,
        current_user: User,
    ) -> RepairResult:
        """
        Ask the model to correct SQL the database rejected.

        Re-runs the same authorization as chat(): the connection is
        re-fetched through DatabaseConnectionService and the conversation
        through ConversationService, so a repair cannot reach a connection
        or a conversation the caller could not have reached on the first
        pass. Cheap, and it means this method is safe to call from anywhere
        rather than trusting its caller to have checked.

        The correction is persisted as a *new* assistant message rather than
        by overwriting the failed one. Two reasons, and the first is not
        negotiable: QueryExecution.message_id is unique, and the failed
        attempt already holds a record against the original message, so a
        second execution under that id could not be written at all. The
        second is that the conversation should show what actually happened.
        The failed statement stays on the record either way.

        No conversation history is passed to the prompt -- see
        build_repair_prompt for why.
        """
        connection = self.database_connection_service.get_connection(
            connection_id, current_user=current_user
        )
        conversation = self.conversation_service.get_conversation(
            conversation_id, current_user=current_user
        )

        # With the failed statement, so the tables it used are described.
        schema_context = self.context_service.build_schema_context(
            connection, current_user, question=f"{question}\n{failed_sql}"
        )
        prompt = self.prompt_service.build_repair(
            schema_context=schema_context,
            question=question,
            failed_sql=failed_sql,
            db_error=db_error,
        )

        provider_row, runtime_provider = self.llm_service.get_active_runtime_provider()

        try:
            result = generate_sql(runtime_provider, prompt)
        except (LLMProviderCallError, ResponseParseError) as exc:
            raise SQLGenerationFailedError(str(exc)) from exc

        answer = str(result.metadata.get('answer') or result.explanation or '')

        assistant_message = self.conversation_service.add_assistant_message(
            conversation,
            content=answer,
            generated_sql=result.sql,
            sql_explanation=result.explanation,
        )

        return RepairResult(
            message_id=assistant_message.id,
            sql=result.sql,
            explanation=answer,
            provider=provider_row.model,
            sql_explanation=result.explanation or '',
        )

    def _resolve_conversation(
        self, *, connection_id: UUID, conversation_id: UUID | None, current_user: User
    ) -> Conversation:
        if conversation_id is None:
            return self.conversation_service.start_conversation(
                connection_id=connection_id, owner=current_user
            )

        conversation = self.conversation_service.get_conversation(
            conversation_id, current_user=current_user
        )
        if conversation.connection_id != connection_id:
            raise ConversationConnectionMismatchError(
                "This conversation belongs to a different database connection"
            )
        return conversation
