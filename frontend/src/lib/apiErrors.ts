import type { AxiosError } from 'axios'

type FastApiValidationItem = {
  msg?: string
}

// Shape used by the /ai/chat and /ai/chat/{id}/confirm SQLValidationError
// handler specifically: detail={"message": "...", "errors": [...]}.
type SQLValidationErrorBody = {
  message?: string
  errors?: string[]
}

type FastApiErrorBody = {
  detail?: string | FastApiValidationItem[] | SQLValidationErrorBody
}

/**
 * FastAPI returns a few different error shapes depending on where the
 * request failed: `{"detail": "some string"}` from a raised HTTPException
 * (409, 401, ...), `{"detail": [{"msg": "...", ...}, ...]}` from pydantic
 * request validation (422), or `{"detail": {"message": "...", "errors":
 * [...]}}` from the SQL validator specifically (also 422, but a custom
 * shape, not pydantic's). This collapses any of them into one readable
 * string so a form's error banner never has to know which one it got.
 */
export function extractErrorMessage(error: unknown, fallback: string): string {
  const axiosError = error as AxiosError<FastApiErrorBody>
  const detail = axiosError?.response?.data?.detail

  if (typeof detail === 'string') {
    return detail
  }

  if (Array.isArray(detail)) {
    const messages = detail.map((item) => item.msg).filter((msg): msg is string => Boolean(msg))
    if (messages.length > 0) {
      return messages.join(' ')
    }
  }

  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    const { message, errors } = detail
    const parts = [message, ...(errors ?? [])].filter((part): part is string => Boolean(part))
    if (parts.length > 0) {
      return parts.join(' — ')
    }
  }

  return fallback
}
