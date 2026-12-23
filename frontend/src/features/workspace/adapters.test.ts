import { describe, expect, it } from 'vitest'
import type { BackendChatResponse } from '../../types'
import { requiresConfirmation, toAssistantMessage, toFailedConfirmation } from './adapters'

const pendingDelete = toAssistantMessage({
  conversation_id: 'c1',
  message_id: 'm1',
  sql: 'DELETE FROM sensor_readings',
  explanation: 'Removes all sensor readings.',
  sql_explanation: '',
  provider: 'test',
  status: 'confirmation_required',
  statement_type: 'DELETE',
  execution: null,
  preview: null,
  repair_attempts: 0,
  original_sql: null,
} satisfies BackendChatResponse)

function httpError(status: number, detail: string) {
  return { response: { status, data: { detail } } }
}

describe('requiresConfirmation', () => {
  it('asks before every write, INSERT included', () => {
    expect(requiresConfirmation('INSERT')).toBe(true)
    expect(requiresConfirmation('UPDATE')).toBe(true)
    expect(requiresConfirmation('DELETE')).toBe(true)
    expect(requiresConfirmation('DDL')).toBe(true)
  })

  it('does not ask before a read', () => {
    expect(requiresConfirmation('SELECT')).toBe(false)
  })
})

describe('toFailedConfirmation', () => {
  it('stops claiming the user is allowed when the server refuses them', () => {
    const failed = toFailedConfirmation(pendingDelete, httpError(403, 'No permission.'))
    expect(failed.status).toBe('failed')
    expect(failed.errorMessage).toBe('No permission.')
    expect(failed.sqlReview?.permissionStatus).toBe('Denied')
  })

  it('leaves permission alone when the failure was something else', () => {
    const failed = toFailedConfirmation(pendingDelete, httpError(409, 'Rows are locked.'))
    expect(failed.status).toBe('failed')
    expect(failed.sqlReview?.permissionStatus).toBe('Allowed')
  })
})
