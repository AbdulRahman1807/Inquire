/**
 * Tests for the result summary and the headline shown under an answer.
 *
 * This is the only place in the product that makes a claim about the *data*
 * in prose. It is computed rather than generated precisely so that claim is
 * always true — which only holds if the arithmetic does.
 */

import { describe, expect, it } from 'vitest'
import {
  buildObservations,
  formatNumber,
  resultHeadline,
  summariseColumns,
  writeHeadline,
} from './summarize'

const rows = (...values: Record<string, unknown>[]) => values

describe('resultHeadline', () => {
  it('says plainly when nothing matched', () => {
    // The most useful thing to tell someone whose filter was too narrow.
    expect(resultHeadline(['a'], [])).toBe('No rows matched.')
  })

  it('states a single value instead of counting it', () => {
    expect(resultHeadline(['customer_count'], rows({ customer_count: 1247 }))).toBe(
      '1,247 customer count',
    )
  })

  it('names the largest when there is one measure to compare', () => {
    const headline = resultHeadline(
      ['line', 'scrap'],
      rows({ line: 'L1', scrap: 92 }, { line: 'L2', scrap: 184 }, { line: 'L3', scrap: 37 }),
    )
    expect(headline).toContain('3 rows')
    expect(headline).toContain('highest is L2 at 184')
  })

  it('marks a truncated result as a sample, not a total', () => {
    const headline = resultHeadline(['k', 'v'], rows({ k: 'a', v: 1 }, { k: 'b', v: 2 }), true)
    expect(headline?.startsWith('First ')).toBe(true)
  })

  it('falls back to a count when there is nothing to rank by', () => {
    expect(resultHeadline(['name'], rows({ name: 'a' }, { name: 'b' }))).toBe('2 rows')
  })

  it('never claims a value it cannot compute', () => {
    // Non-numeric data must not produce "highest is … at NaN".
    const headline = resultHeadline(
      ['k', 'v'],
      rows({ k: 'a', v: 'x' }, { k: 'b', v: 'y' }),
    )
    expect(headline).not.toContain('NaN')
  })
})

describe('summariseColumns', () => {
  it('computes numeric range, mean and total', () => {
    const [summary] = summariseColumns(['v'], rows({ v: 2 }, { v: 4 }, { v: 6 }))
    expect(summary.detail).toEqual({ kind: 'numeric', min: 2, max: 6, mean: 4, sum: 12 })
  })

  it('ignores blanks when averaging rather than treating them as zero', () => {
    const [summary] = summariseColumns(['v'], rows({ v: 10 }, { v: null }))
    expect(summary.detail).toMatchObject({ mean: 10, sum: 10 })
    expect(summary.profile.nullCount).toBe(1)
  })

  it('reports the most common value for text', () => {
    const [summary] = summariseColumns(
      ['status'],
      rows({ status: 'open' }, { status: 'open' }, { status: 'closed' }),
    )
    expect(summary.detail).toMatchObject({ kind: 'category', distinctCount: 2, topValue: 'open' })
  })
})

describe('buildObservations', () => {
  it('leads with emptiness, because that is usually a mistake', () => {
    expect(buildObservations([], 0, false)[0]).toContain('no rows')
  })

  it('says when figures describe a page rather than a table', () => {
    const notes = buildObservations(summariseColumns(['v'], rows({ v: 1 })), 1, true)
    expect(notes.some((n) => n.includes('not the full table'))).toBe(true)
  })

  it('flags a column that is mostly blank', () => {
    const data = rows({ v: 1 }, { v: null }, { v: null }, { v: null })
    const notes = buildObservations(summariseColumns(['v'], data), 4, false)
    expect(notes.some((n) => n.includes('blank in 75%'))).toBe(true)
  })

  it('stays quiet when there is nothing worth saying', () => {
    const data = rows({ v: 1 }, { v: 2 }, { v: 3 })
    expect(buildObservations(summariseColumns(['v'], data), 3, false)).toEqual([])
  })
})

describe('writeHeadline', () => {
  it('says what the write did instead of that nothing matched', () => {
    expect(writeHeadline('UPDATE', 1)).toBe('1 row changed.')
    expect(writeHeadline('DELETE', 1247)).toBe('1,247 rows removed.')
    expect(writeHeadline('INSERT', 2)).toBe('2 rows added.')
    expect(writeHeadline('UPDATE', 0)).toBe('0 rows changed.')
  })

  it('does not count rows for a structure change', () => {
    expect(writeHeadline('DDL', 0)).toBe('The database structure was changed.')
  })
})

describe('formatNumber', () => {
  it('groups thousands', () => {
    expect(formatNumber(1247)).toBe('1,247')
  })

  it('gives a value no more precision than it earns', () => {
    expect(formatNumber(1234.5678)).toBe('1,234.6')
    expect(formatNumber(0.123456)).toBe('0.1235')
  })
})
