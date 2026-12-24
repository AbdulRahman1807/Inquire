import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardHeader } from '../../components/ui/Card'
import { TextInput } from '../../components/ui/TextInput'
import type { SchemaNote } from '../../types/moduleA'
import { NoteField } from './NoteField'

type TermsCardProps = {
  terms: SchemaNote[]
  canEdit: boolean
  onSave: (term: string, note: string) => Promise<boolean>
}

export function TermsCard({ terms, canEdit, onSave }: TermsCardProps) {
  const [term, setTerm] = useState('')
  const [meaning, setMeaning] = useState('')

  if (terms.length === 0 && !canEdit) return null

  return (
    <Card>
      <CardHeader
        description="Words your team uses, and what they mean in this database. Everyone who can ask questions here may see them."
        title="Business terms"
      />
      <div className="grid gap-4 p-5">
        {terms.map((item) => (
          <div className="grid gap-1" key={item.term}>
            <p className="text-sm font-semibold text-slate-950 dark:text-zinc-100">{item.term}</p>
            <NoteField
              canEdit={canEdit}
              note={item.note}
              onSave={(note) => onSave(item.term, note)}
              subject={item.term}
            />
          </div>
        ))}
        {canEdit && (
          <form
            className="grid items-end gap-3 md:grid-cols-[1fr_2fr_auto]"
            onSubmit={async (e) => {
              e.preventDefault()
              if (await onSave(term, meaning)) {
                setTerm('')
                setMeaning('')
              }
            }}
          >
            <TextInput
              label="Term"
              maxLength={255}
              name="new-term"
              onChange={(e) => setTerm(e.target.value)}
              placeholder="Active customer"
              value={term}
            />
            <TextInput
              label="Meaning"
              maxLength={500}
              name="new-term-meaning"
              onChange={(e) => setMeaning(e.target.value)}
              placeholder="Ordered in the last 90 days"
              value={meaning}
            />
            <Button disabled={!term.trim() || !meaning.trim()} type="submit">
              Add term
            </Button>
          </form>
        )}
      </div>
    </Card>
  )
}
