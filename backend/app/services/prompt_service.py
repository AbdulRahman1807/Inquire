from app.ai.context.conversation_context import ConversationContext
from app.ai.context.schema_context import SchemaContext
from app.ai.prompts.prompt_builder import BuiltPrompt, build_prompt


class PromptService:
    """Thin wrapper around app.ai.prompts.prompt_builder for the service layer."""

    def build(
        self,
        *,
        schema_context: SchemaContext,
        conversation_context: ConversationContext,
        question: str,
    ) -> BuiltPrompt:
        return build_prompt(
            schema_context=schema_context,
            conversation_context=conversation_context,
            question=question,
        )
