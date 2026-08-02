from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from app.ai.generation.sql_generator import generate_sql
from app.ai.providers.openai_compatible import LLMProviderCallError
from app.ai.generation.response_parser import ResponseParseError
from app.models.conversation import Conversation
from app.models.user import User
from app.services.context_service import ContextService
from app.services.conversation_service import ConversationService
from app.services.database_connection_service import DatabaseConnectionService
from app.services.exceptions import ConversationConnectionMismatchError, SQLGenerationFailedError
from app.services.llm_service import LLMService
from app.services.prompt_service import PromptService

if TYPE_CHECKING:
    from app.schemas.execution import ExecutionResponse, WritePreview


@dataclass
class ChatResult:
    conversation_id: UUID
    message_id: UUID
    sql: str
    explanation: str
    provider: str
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

        schema_context = self.context_service.build_schema_context(connection)
        prompt = self.prompt_service.build(
            schema_context=schema_context,
            conversation_context=conversation_context,
            question=message,
        )

        provider_row, runtime_provider = self.llm_service.get_active_runtime_provider()

        try:
            result = generate_sql(runtime_provider, prompt)
        except (LLMProviderCallError, ResponseParseError) as exc:
            raise SQLGenerationFailedError(str(exc)) from exc

        assistant_message = self.conversation_service.add_assistant_message(
            conversation, content=result.explanation, generated_sql=result.sql
        )

        return ChatResult(
            conversation_id=conversation.id,
            message_id=assistant_message.id,
            sql=result.sql,
            explanation=result.explanation,
            provider=provider_row.model,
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
