import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { TextInput } from '../../components/ui/TextInput'

type NoteFieldProps = {
  /** What the note is about, for screen readers. */
  subject: string
  note: string
  canEdit: boolean
  /** Resolves to whether the note was saved. An empty note removes it. */
  onSave: (note: string) => Promise<boolean>
}

export function NoteField({ subject, note, canEdit, onSave }: NoteFieldProps) {
  const [draft, setDraft] = useState<string | null>(null)
  const [isSaving, setIsSaving] = useState(false)

  if (draft === null) {
    if (!note && !canEdit) return null
    return (
      <div className="flex items-start justify-between gap-3 text-sm">
        <p className="min-w-0 break-words text-slate-700 dark:text-zinc-300">{note}</p>
        {canEdit && (
          <button
            aria-label={`${note ? 'Edit' : 'Add'} note on ${subject}`}
            className="shrink-0 text-xs font-medium text-cyan-700 hover:underline dark:text-cyan-400"
            onClick={() => setDraft(note)}
            type="button"
          >
            {note ? 'Edit' : 'Add note'}
          </button>
        )}
      </div>
    )
  }

  return (
    <form
      className="grid gap-2"
      onSubmit={async (e) => {
        e.preventDefault()
        setIsSaving(true)
        if (await onSave(draft)) setDraft(null)
        setIsSaving(false)
      }}
    >
      <TextInput
        aria-label={`Note on ${subject}`}
        autoFocus
        label=""
        maxLength={500}
        onChange={(e) => setDraft(e.target.value)}
        placeholder="Leave empty to remove"
        value={draft}
      />
      <div className="flex gap-2">
        <Button disabled={isSaving} type="submit">
          Save
        </Button>
        <Button onClick={() => setDraft(null)} type="button" variant="secondary">
          Cancel
        </Button>
      </div>
    </form>
  )
}
