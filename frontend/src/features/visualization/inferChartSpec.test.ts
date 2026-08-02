/**
 * Tests for chart inference.
 *
 * These exist because the heuristics here were wrong twice, in the same
 * direction both times, and both times the only thing that caught it was
 * rendering a chart and looking at it. Every case below is a shape that
 * broke, or the shape whose absence let it break.
 *
 * The bias worth defending: false negatives (no chart offered) are cheap,
 * because the table is always there. False positives — a chart that silently
 * drops a series or plots a primary key — are expensive, because they look
 * like answers.
 */

import { describe, expect, it } from 'vitest'
import { buildPoints, inferChartSpec, profileColumn } from './inferChartSpec'

const rows = (...values: Record<string, unknown>[]) => values

describe('column profiling', () => {
  it('recognises numbers, dates, text and booleans', () => {
    const data = rows(
      { n: 1, d: '2026-07-01', t: 'a', b: true },
      { n: 2, d: '2026-07-02', t: 'b', b: false },
    )
    expect(profileColumn('n', data).role).toBe('numeric')
    expect(profileColumn('d', data).role).toBe('temporal')
    expect(profileColumn('t', data).role).toBe('categorical')
    expect(profileColumn('b', data).role).toBe('boolean')
  })

  it('treats a numeric string as numeric', () => {
    // Some drivers return DECIMAL as a string to preserve precision.
    expect(profileColumn('n', rows({ n: '12.50' }, { n: '3.25' })).role).toBe('numeric')
  })

  it('does not claim a role a column only sometimes holds', () => {
    const mixed = rows({ v: 1 }, { v: 'not a number' })
    expect(profileColumn('v', mixed).role).toBe('categorical')
  })

  it('counts blanks separately from values', () => {
    const profile = profileColumn('v', rows({ v: 1 }, { v: null }, { v: undefined }))
    expect(profile.nullCount).toBe(2)
    expect(profile.role).toBe('numeric')
  })
})

describe('choosing a form', () => {
  it('renders a lone value as a number, not a one-bar chart', () => {
    const spec = inferChartSpec(['customer_count'], rows({ customer_count: 1247 }))
    expect(spec?.form).toBe('stat')
  })

  it('charts a GROUP BY result — one row per category', () => {
    // REGRESSION: an earlier rule required categories to repeat, which
    // rejected every aggregate query, i.e. exactly what people chart.
    const spec = inferChartSpec(
      ['line', 'scrap'],
      rows(
        { line: 'L1', scrap: 184 },
        { line: 'L2', scrap: 92 },
        { line: 'L3', scrap: 143 },
      ),
    )
    expect(spec?.form).toBe('bar')
    expect(spec?.labelColumn).toBe('line')
    expect(spec?.valueColumns).toEqual(['scrap'])
  })

  it('keeps every measure when several rise together', () => {
    // REGRESSION: a "strictly ascending means it's a key" rule dropped
    // `scrapped` and `reworked` here. Three rising numbers is a trend.
    const spec = inferChartSpec(
      ['shift', 'produced', 'scrapped', 'reworked'],
      rows(
        { shift: 'Morning', produced: 4200, scrapped: 180, reworked: 96 },
        { shift: 'Afternoon', produced: 3950, scrapped: 260, reworked: 140 },
        { shift: 'Night', produced: 2800, scrapped: 410, reworked: 220 },
      ),
    )
    expect(spec?.valueColumns).toEqual(['produced', 'scrapped', 'reworked'])
  })

  it('prefers a date axis and calls it a trend', () => {
    const spec = inferChartSpec(
      ['recorded_at', 'oee'],
      rows({ recorded_at: '2026-07-01', oee: 61 }, { recorded_at: '2026-07-02', oee: 68 }),
    )
    expect(spec?.form).toBe('line')
    expect(spec?.labelColumn).toBe('recorded_at')
  })

  it('picks the lowest-cardinality column as the axis', () => {
    // The grouping key of an aggregate has the fewest distinct values.
    const spec = inferChartSpec(
      ['order_ref', 'status', 'total'],
      rows(
        { order_ref: 'A1', status: 'open', total: 10 },
        { order_ref: 'A2', status: 'open', total: 20 },
        { order_ref: 'A3', status: 'closed', total: 30 },
      ),
    )
    expect(spec?.labelColumn).toBe('status')
  })
})

describe('refusing to chart', () => {
  it('offers nothing for an empty result', () => {
    expect(inferChartSpec(['a'], [])).toBeNull()
  })

  it('offers nothing when there is no measure', () => {
    expect(
      inferChartSpec(['name', 'email'], rows({ name: 'a', email: 'a@b.c' })),
    ).toBeNull()
  })

  it('offers nothing when there is nothing to plot against', () => {
    // Numbers with no date and no repeating category: a table.
    expect(inferChartSpec(['total'], rows({ total: 1 }, { total: 2 }, { total: 3 }))).toBeNull()
  })

  it('ignores a column named like an identifier', () => {
    const spec = inferChartSpec(
      ['status', 'customer_id'],
      rows({ status: 'open', customer_id: 8172 }, { status: 'closed', customer_id: 4409 }),
    )
    expect(spec).toBeNull()
  })

  it('ignores an unnamed row counter but keeps a real measure', () => {
    const spec = inferChartSpec(
      ['label', 'seq', 'amount'],
      rows(
        { label: 'a', seq: 1, amount: 90 },
        { label: 'b', seq: 2, amount: 40 },
        { label: 'c', seq: 3, amount: 70 },
        { label: 'd', seq: 4, amount: 10 },
        { label: 'e', seq: 5, amount: 55 },
      ),
    )
    expect(spec?.valueColumns).toEqual(['amount'])
  })
})

describe('capping what a chart shows', () => {
  it('drops series past the categorical ceiling rather than inventing hues', () => {
    const spec = inferChartSpec(
      ['k', 'a', 'b', 'c', 'd', 'e'],
      rows(
        { k: 'x', a: 1, b: 2, c: 3, d: 4, e: 5 },
        { k: 'y', a: 9, b: 8, c: 7, d: 6, e: 5 },
      ),
    )
    expect(spec?.valueColumns).toHaveLength(4)
    expect(spec?.droppedSeries).toEqual(['e'])
  })

  it('keeps the largest categories and says how many it kept', () => {
    // Values are deliberately not 0,1,2,… — that is a row counter, and the
    // code is right to refuse to chart one. (This fixture was wrong first;
    // the test caught it.)
    const many = Array.from({ length: 40 }, (_, i) => ({ k: `k${i}`, v: (i * 37) % 91 }))
    const spec = inferChartSpec(['k', 'v'], many)!
    expect(spec.truncatedTo).toBe(15)

    const points = buildPoints(spec, many)
    expect(points).toHaveLength(15)
    // Sorted by magnitude, so the biggest survives the cut.
    const biggest = Math.max(...many.map((r) => r.v))
    expect(points[0].values[0]).toBe(biggest)
  })
})

describe('building points', () => {
  it('sums duplicate labels instead of drawing the same x twice', () => {
    const spec = inferChartSpec(
      ['region', 'sales'],
      rows(
        { region: 'North', sales: 10 },
        { region: 'North', sales: 15 },
        { region: 'South', sales: 7 },
      ),
    )!
    const points = buildPoints(spec, [
      { region: 'North', sales: 10 },
      { region: 'North', sales: 15 },
      { region: 'South', sales: 7 },
    ])
    expect(points.find((p) => p.label === 'North')?.values[0]).toBe(25)
  })

  it('orders a time series chronologically', () => {
    const data = rows(
      { d: '2026-07-03', v: 3 },
      { d: '2026-07-01', v: 1 },
      { d: '2026-07-02', v: 2 },
    )
    const spec = inferChartSpec(['d', 'v'], data)!
    expect(buildPoints(spec, data).map((p) => p.values[0])).toEqual([1, 2, 3])
  })

  it('keeps a gap as a gap rather than a zero', () => {
    // A missing measurement is not a measurement of zero.
    const data = rows({ k: 'a', v: null }, { k: 'b', v: 5 })
    const spec = inferChartSpec(['k', 'v'], [{ k: 'a', v: 1 }, { k: 'b', v: 5 }])!
    expect(buildPoints(spec, data).find((p) => p.label === 'a')?.values[0]).toBeNull()
  })
})
