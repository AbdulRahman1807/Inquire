/**
 * Per-column summary statistics for a result set.
 *
 * The audience is someone who was hired not to read SQL. "1,247 rows" tells
 * them nothing; "scrap_qty ranges 0–184, averages 12.4, and 31 rows are
 * blank" tells them whether the answer is plausible before they act on it.
 *
 * Everything here is computed from the rows already on the client. Nothing is
 * estimated and nothing is fetched -- which also means every figure describes
 * the returned page, not the whole table. `truncated` on the execution
 * response is what says whether those are the same thing, and the panel
 * surfaces it rather than quietly implying totals.
 */

import type { QueryType } from '../../types'
import { profileColumns, type ColumnProfile } from './inferChartSpec'

export interface NumericSummary {
  kind: 'numeric'
  min: number
  max: number
  mean: number
  sum: number
}

export interface CategorySummary {
  kind: 'category'
  distinctCount: number
  topValue: string
  topCount: number
}

export interface ColumnSummary {
  profile: ColumnProfile
  detail: NumericSummary | CategorySummary | null
}

function toNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) return parsed
  }
  return null
}

function summariseNumeric(name: string, rows: Record<string, unknown>[]): NumericSummary | null {
  let min = Infinity
  let max = -Infinity
  let sum = 0
  let count = 0

  for (const row of rows) {
    const value = toNumber(row[name])
    if (value === null) continue
    min = Math.min(min, value)
    max = Math.max(max, value)
    sum += value
    count += 1
  }

  if (count === 0) return null
  return { kind: 'numeric', min, max, mean: sum / count, sum }
}

function summariseCategory(name: string, rows: Record<string, unknown>[]): CategorySummary | null {
  const counts = new Map<string, number>()

  for (const row of rows) {
    const value = row[name]
    if (value === null || value === undefined) continue
    const key = String(value)
    counts.set(key, (counts.get(key) ?? 0) + 1)
  }

  if (counts.size === 0) return null

  let topValue = ''
  let topCount = 0
  for (const [value, count] of counts) {
    if (count > topCount) {
      topValue = value
      topCount = count
    }
  }

  return { kind: 'category', distinctCount: counts.size, topValue, topCount }
}

export function summariseColumns(
  columns: string[],
  rows: Record<string, unknown>[],
): ColumnSummary[] {
  const profiles = profileColumns(columns, rows)

  return profiles.map((profile) => {
    if (profile.role === 'numeric') {
      return { profile, detail: summariseNumeric(profile.name, rows) }
    }
    if (profile.role === 'categorical' || profile.role === 'boolean') {
      return { profile, detail: summariseCategory(profile.name, rows) }
    }
    return { profile, detail: null }
  })
}

/**
 * Short observations worth putting in front of someone before they act.
 *
 * Deliberately few and deliberately dull. These are facts about the shape of
 * the result -- emptiness, missing values, a single dominant category -- not
 * interpretations of the business. This layer has no idea what the numbers
 * mean, and inventing an insight it cannot support would be worse than
 * showing none.
 */
export function buildObservations(
  summaries: ColumnSummary[],
  rowCount: number,
  truncated: boolean,
): string[] {
  const notes: string[] = []

  if (rowCount === 0) {
    return ['This query matched no rows — the filters may be narrower than intended.']
  }

  if (truncated) {
    notes.push(
      `Showing the first ${rowCount.toLocaleString()} rows. The figures below describe those rows, not the full table.`,
    )
  }

  for (const { profile, detail } of summaries) {
    if (profile.nullCount === rowCount) {
      notes.push(`Every value in "${profile.name}" is blank.`)
      continue
    }
    if (profile.nullCount > 0) {
      const pct = Math.round((profile.nullCount / rowCount) * 100)
      if (pct >= 20) {
        notes.push(`"${profile.name}" is blank in ${pct}% of rows.`)
      }
    }
    if (detail?.kind === 'category' && detail.distinctCount === 1) {
      notes.push(`Every row has the same "${profile.name}" (${detail.topValue}).`)
    }
    if (detail?.kind === 'category' && rowCount >= 5) {
      const share = detail.topCount / rowCount
      if (share >= 0.8 && detail.distinctCount > 1) {
        notes.push(
          `${Math.round(share * 100)}% of rows share one "${profile.name}" (${detail.topValue}).`,
        )
      }
    }
    if (detail?.kind === 'numeric' && detail.min === detail.max) {
      notes.push(`"${profile.name}" is ${formatNumber(detail.min)} in every row.`)
    }
  }

  return notes
}

/**
 * One line about what actually came back, computed from the rows.
 *
 * This sits under the model's restatement of the question and is the first
 * thing in a response that describes the *data* rather than the request. It
 * is computed, never generated: the model writes its answer before the query
 * has run, so anything it said about results would be invention, and this
 * product has no evaluation behind its SQL accuracy to justify that risk.
 *
 * Returns null when there is nothing worth saying — the row count is already
 * on screen, so repeating it as prose is noise.
 */
/** What a finished write did. It returns no rows, so resultHeadline would say nothing matched. */
export function writeHeadline(queryType: QueryType, affectedRows: number): string {
  if (queryType === 'DDL') return 'The database structure was changed.'
  const verb = queryType === 'INSERT' ? 'added' : queryType === 'DELETE' ? 'removed' : 'changed'
  return `${formatNumber(affectedRows)} ${affectedRows === 1 ? 'row' : 'rows'} ${verb}.`
}

export function resultHeadline(
  columns: string[],
  rows: Record<string, unknown>[],
  truncated = false,
): string | null {
  if (rows.length === 0) return 'No rows matched.'

  const summaries = summariseColumns(columns, rows)
  const numeric = summaries.filter(
    (s): s is ColumnSummary & { detail: NumericSummary } => s.detail?.kind === 'numeric',
  )

  // A single value is the whole answer: say it, don't count it.
  if (rows.length === 1 && numeric.length === 1) {
    return `${formatNumber(numeric[0].detail.sum)} ${numeric[0].profile.name.replace(/_/g, ' ')}`
  }

  const rowPart = `${truncated ? 'First ' : ''}${formatNumber(rows.length)} ${
    rows.length === 1 ? 'row' : 'rows'
  }`

  // With one measure and something to label it by, name the biggest — the
  // question behind "show me X by Y" is usually "which Y is worst".
  const label = summaries.find(
    (s) => s.detail?.kind === 'category' && s.profile.distinctCount >= 2,
  )
  if (numeric.length === 1 && label && rows.length > 1) {
    const key = numeric[0].profile.name
    let top = rows[0]
    for (const row of rows) {
      if (Number(row[key]) > Number(top[key])) top = row
    }
    const topValue = Number(top[key])
    if (Number.isFinite(topValue)) {
      return `${rowPart} · highest is ${String(top[label.profile.name])} at ${formatNumber(topValue)}`
    }
  }

  return rowPart
}

/** Compact, locale-aware, and never more precision than the value earns. */
export function formatNumber(value: number): string {
  if (Number.isInteger(value)) return value.toLocaleString()
  const magnitude = Math.abs(value)
  const digits = magnitude >= 100 ? 1 : magnitude >= 1 ? 2 : 4
  return value.toLocaleString(undefined, { maximumFractionDigits: digits })
}
