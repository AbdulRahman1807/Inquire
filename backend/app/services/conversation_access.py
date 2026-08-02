from app.models.conversation import Conversation
from app.models.user import User
from app.services.exceptions import ConversationAccessDeniedError


def authorize_conversation_access(conversation: Conversation, current_user: User) -> None:
    """Same shape as authorize_connection_access: owner or superuser only."""
    if current_user.is_superuser:
        return
    if conversation.user_id != current_user.id:
        raise ConversationAccessDeniedError("You do not have access to this conversation")
