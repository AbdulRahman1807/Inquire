/**
 * Tests for axis maths.
 *
 * Axis ticks are the values a chart doesn't directly label, so they have to
 * be both correct and readable. The awkward cases here — a flat series, a
 * zero range, floating-point drift on the last tick — are the ones that make
 * an axis quietly wrong rather than obviously broken.
 */

import { describe, expect, it } from 'vitest'
import { barPath, linearScale, niceTicks, truncateLabel, valueDomain } from './scales'

describe('niceTicks', () => {
  it('rounds to values a person would choose', () => {
    expect(niceTicks(0, 184)).toEqual([0, 50, 100, 150, 200])
    expect(niceTicks(0, 4200)).toEqual([0, 1000, 2000, 3000, 4000, 5000])
  })

  it('spans a domain that crosses zero', () => {
    const ticks = niceTicks(-160, 120)
    expect(ticks).toContain(0)
    expect(ticks[0]).toBeLessThanOrEqual(-160)
    expect(ticks[ticks.length - 1]).toBeGreaterThanOrEqual(120)
  })

  it('gives a flat series somewhere to sit', () => {
    // Without this a constant series collapses onto the baseline.
    expect(niceTicks(50, 50).length).toBeGreaterThan(1)
    expect(niceTicks(0, 0)).toEqual([0, 1])
  })

  it('does not emit a tick that is 9.999999 rendered as 10', () => {
    for (const tick of niceTicks(0, 1)) {
      expect(Number(tick.toFixed(10))).toBe(tick)
    }
  })

  it('survives values that are not finite', () => {
    expect(niceTicks(NaN, 10)).toEqual([0])
  })
})

describe('valueDomain', () => {
  it('anchors at zero so bar length stays honest', () => {
    // A truncated axis exaggerates small differences into large ones.
    expect(valueDomain([[95, 100, 98]])).toEqual([0, 100])
  })

  it('opens both sides when the data crosses zero', () => {
    expect(valueDomain([[120, -85, 40]])).toEqual([-85, 120])
  })

  it('anchors at zero from below when everything is negative', () => {
    expect(valueDomain([[-5, -20]])).toEqual([-20, 0])
  })

  it('ignores gaps', () => {
    expect(valueDomain([[null, 10, null]])).toEqual([0, 10])
  })

  it('falls back to a usable domain with no data at all', () => {
    expect(valueDomain([[null]])).toEqual([0, 1])
  })
})

describe('linearScale', () => {
  it('maps a domain onto pixels, inverted for SVG', () => {
    const scale = linearScale(0, 100, 200, 0)
    expect(scale(0)).toBe(200)
    expect(scale(100)).toBe(0)
    expect(scale(50)).toBe(100)
  })

  it('does not divide by zero on an empty domain', () => {
    expect(Number.isFinite(linearScale(5, 5, 200, 0)(5))).toBe(true)
  })
})

describe('barPath', () => {
  it('rounds the data end and squares the baseline', () => {
    const path = barPath(0, 0, 20, 100, 4, 'up')
    // Curves at the top, straight lines down to the foot.
    expect(path).toContain('Q')
    expect(path.endsWith('Z')).toBe(true)
  })

  it('clamps the radius so a short bar stays a bar', () => {
    // A 2px-tall bar with a 4px radius would curl into a lozenge.
    expect(barPath(0, 0, 20, 2, 4, 'up')).toContain('Q')
  })

  it('draws nothing for a zero-height bar', () => {
    expect(barPath(0, 0, 20, 0, 4, 'up')).toBe('')
  })
})

describe('truncateLabel', () => {
  it('leaves a short label alone', () => {
    expect(truncateLabel('Line 1', 10)).toBe('Line 1')
  })

  it('ellipsises rather than letting text collide', () => {
    expect(truncateLabel('Line 1 — Assembly', 8)).toBe('Line 1 …')
  })
})
