/**
 * Decides whether a result set can be charted, and as what.
 *
 * This runs on the rows the API already returned, not on database column
 * types. The execution response carries column *names* and JSON values, so
 * the roles below are inferred from the data itself. That is a deliberate
 * trade: it costs some precision (an integer primary key looks like a
 * measure until the heuristics below rule it out) and buys a feature that
 * needs no API change, no migration, and no second round trip.
 *
 * The governing principle is that **not everything should be a chart**. A
 * single number is a number, not a one-bar bar chart. Seven unrelated text
 * columns are a table. Returning `null` is a correct and common answer, and
 * the table view is always there behind it.
 */

import { MAX_SERIES } from './palette'

export type ColumnRole = 'temporal' | 'numeric' | 'categorical' | 'boolean' | 'unusable'

export interface ColumnProfile {
  name: string
  role: ColumnRole
  /** Distinct non-null values, capped while scanning; used for cardinality rules. */
  distinctCount: number
  nullCount: number
}

export type ChartForm = 'stat' | 'bar' | 'line'

export interface ChartSpec {
  form: ChartForm
  /** The column along the x axis. Absent for a stat tile. */
  labelColumn?: string
  /** Numeric columns plotted, in stable column order. */
  valueColumns: string[]
  /** Set when categories were dropped to keep the chart readable. */
  truncatedTo?: number
  /** Set when series were dropped past the categorical ceiling. */
  droppedSeries?: string[]
  reason: string
}

/** Above this a bar chart stops being readable, so the tail is dropped. */
const MAX_CATEGORIES = 15

const ISO_DATE = /^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}|$)/

function isTemporalValue(value: unknown): boolean {
  if (typeof value !== 'string') return false
  if (!ISO_DATE.test(value)) return false
  return !Number.isNaN(Date.parse(value))
}

/**
 * Numbers arrive as numbers (the backend serialises Decimal to float), but a
 * numeric-looking string is still numeric for charting purposes -- some
 * drivers return DECIMAL as a string to preserve precision.
 */
function asNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) return parsed
  }
  return null
}

export function profileColumn(
  name: string,
  rows: Record<string, unknown>[],
): ColumnProfile {
  const distinct = new Set<string>()
  let nullCount = 0
  let temporal = 0
  let numeric = 0
  let boolean = 0
  let present = 0

  for (const row of rows) {
    const value = row[name]
    if (value === null || value === undefined) {
      nullCount += 1
      continue
    }
    present += 1
    // Cap the set so a million-row result doesn't build a million-entry Set.
    if (distinct.size <= MAX_CATEGORIES * 4) distinct.add(String(value))

    if (typeof value === 'boolean') boolean += 1
    else if (isTemporalValue(value)) temporal += 1
    else if (asNumber(value) !== null) numeric += 1
  }

  const profile = { name, distinctCount: distinct.size, nullCount }

  if (present === 0) return { ...profile, role: 'unusable' }
  // A column earns a role only if it holds it consistently. Mixed columns
  // fall through to categorical, where being wrong is cheap.
  if (boolean === present) return { ...profile, role: 'boolean' }
  if (temporal === present) return { ...profile, role: 'temporal' }
  if (numeric === present) return { ...profile, role: 'numeric' }
  return { ...profile, role: 'categorical' }
}

export function profileColumns(
  columns: string[],
  rows: Record<string, unknown>[],
): ColumnProfile[] {
  return columns.map((name) => profileColumn(name, rows))
}

/**
 * Numeric columns that are plausibly *measures* rather than identifiers.
 *
 * An `id` column is numeric and charting it produces a meaningless staircase.
 * Name-based exclusion is a heuristic and will occasionally be wrong, which is
 * why it only ever removes a *candidate* -- the table still shows the column,
 * and a wrong guess costs a chart nobody wanted.
 */
const IDENTIFIER_NAME = /(^|_)(id|uuid|guid|key|code|no|num(ber)?)$/i

/**
 * A row counter: consecutive whole numbers stepping by exactly one.
 *
 * This test has been wrong twice, in the same direction both times, so the
 * bar is now deliberately high. First it rejected any numeric column whose
 * values were all distinct — which throws away every `GROUP BY` result,
 * since five groups produce five distinct measurements. Then it rejected any
 * ascending run of three or more, which is simply what a rising trend looks
 * like: 180, 260, 410 is a real measurement, not a key.
 *
 * Requiring a contiguous +1 step over at least five rows leaves only things
 * that really are counters (`ROW_NUMBER()`, a fresh serial). Genuine
 * measurements essentially never march up by exactly one for five rows, and
 * the cost of a false negative is one useless series in a chart, while the
 * cost of a false positive is a chart that silently drops real data.
 *
 * Named identifier columns are caught separately and more reliably by
 * IDENTIFIER_NAME; this only covers the unnamed case.
 */
function looksSequential(name: string, rows: Record<string, unknown>[]): boolean {
  if (rows.length < 5) return false

  let previous: number | null = null

  for (const row of rows) {
    const value = asNumber(row[name])
    if (value === null || !Number.isInteger(value)) return false
    if (previous !== null && value !== previous + 1) return false
    previous = value
  }

  return true
}

function isMeasure(
  profile: ColumnProfile,
  rows: Record<string, unknown>[],
): boolean {
  if (profile.role !== 'numeric') return false
  if (IDENTIFIER_NAME.test(profile.name)) return false
  if (looksSequential(profile.name, rows)) return false
  return true
}

export function inferChartSpec(
  columns: string[],
  rows: Record<string, unknown>[],
): ChartSpec | null {
  if (rows.length === 0 || columns.length === 0) return null

  const profiles = profileColumns(columns, rows)
  const byName = new Map(profiles.map((p) => [p.name, p]))

  const measures = columns.filter((name) => isMeasure(byName.get(name)!, rows))
  if (measures.length === 0) return null

  // --- A single number is a number ------------------------------------
  // "How many customers do we have?" returns one row, one value. A one-bar
  // bar chart of that is the most common way a chart misses its point.
  if (rows.length === 1 && measures.length === 1 && columns.length <= 2) {
    return {
      form: 'stat',
      valueColumns: measures,
      reason: 'A single value reads better as a number than as a chart.',
    }
  }

  const temporal = columns.find((name) => byName.get(name)!.role === 'temporal')

  // The grouping key of an aggregate has the fewest distinct values, so the
  // lowest-cardinality candidate is the one the reader is comparing across.
  //
  // Note there is no "must repeat" rule. A GROUP BY returns exactly one row
  // per category, which is the canonical shape of a chartable result -- an
  // earlier version required repetition and so rejected almost every query
  // worth charting.
  const categorical = columns
    .map((name) => byName.get(name)!)
    .filter((p) => (p.role === 'categorical' || p.role === 'boolean') && p.distinctCount >= 2)
    .sort((a, b) => a.distinctCount - b.distinctCount)[0]?.name

  const labelColumn = temporal ?? categorical
  if (!labelColumn) return null

  // Series past the ceiling are dropped rather than given generated hues.
  const kept = measures.slice(0, MAX_SERIES)
  const droppedSeries = measures.slice(MAX_SERIES)

  if (temporal) {
    return {
      form: 'line',
      labelColumn: temporal,
      valueColumns: kept,
      droppedSeries: droppedSeries.length ? droppedSeries : undefined,
      reason: 'A value measured over time reads as a trend.',
    }
  }

  const distinct = byName.get(labelColumn)!.distinctCount
  return {
    form: 'bar',
    labelColumn,
    valueColumns: kept,
    truncatedTo: distinct > MAX_CATEGORIES ? MAX_CATEGORIES : undefined,
    droppedSeries: droppedSeries.length ? droppedSeries : undefined,
    reason: 'Comparing a measure across categories reads as length.',
  }
}

export interface ChartPoint {
  label: string
  values: (number | null)[]
}

/**
 * Collapse rows into plot points, aggregating duplicate labels by sum.
 *
 * Grouping matters because SQL results routinely carry repeats -- one row per
 * order, charted by month. Plotting them unaggregated draws the same x twice
 * and reads as noise.
 */
export function buildPoints(
  spec: ChartSpec,
  rows: Record<string, unknown>[],
): ChartPoint[] {
  if (!spec.labelColumn) return []

  const totals = new Map<string, (number | null)[]>()

  for (const row of rows) {
    const raw = row[spec.labelColumn]
    const label = raw === null || raw === undefined ? '—' : String(raw)
    const existing = totals.get(label) ?? spec.valueColumns.map(() => null)

    spec.valueColumns.forEach((column, index) => {
      const value = asNumber(row[column])
      if (value === null) return
      existing[index] = (existing[index] ?? 0) + value
    })

    totals.set(label, existing)
  }

  let points: ChartPoint[] = [...totals].map(([label, values]) => ({ label, values }))

  if (spec.form === 'line') {
    // Time only reads as a trend in order.
    points.sort((a, b) => Date.parse(a.label) - Date.parse(b.label))
  } else if (spec.truncatedTo) {
    // Keep the largest, since those are what a magnitude comparison is about.
    points.sort((a, b) => (b.values[0] ?? 0) - (a.values[0] ?? 0))
    points = points.slice(0, spec.truncatedTo)
  }

  return points
}
