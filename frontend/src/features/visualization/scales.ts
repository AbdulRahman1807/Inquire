/**
 * Axis maths. Pure functions, deliberately outside the components so the
 * parts that are easy to get subtly wrong can be tested directly.
 */

/**
 * Round a range outward to "nice" bounds and produce clean tick values.
 *
 * Axis ticks carry every value that isn't directly labelled, so they have to
 * be readable at a glance: 0 / 2,000 / 4,000, never 0 / 1,873 / 3,746. The
 * 1-2-5 progression is the standard way to get there and is what makes a
 * tick interval look chosen rather than computed.
 */
export function niceTicks(min: number, max: number, targetCount = 5): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0]

  // A flat series still needs an axis. Give it one tick above and below so
  // the line has somewhere to sit instead of collapsing onto the baseline.
  if (min === max) {
    if (min === 0) return [0, 1]
    const pad = Math.abs(min) * 0.5
    return niceTicks(min - pad, max + pad, targetCount)
  }

  const rawStep = (max - min) / Math.max(1, targetCount)
  const magnitude = 10 ** Math.floor(Math.log10(rawStep))
  const normalised = rawStep / magnitude

  let step: number
  if (normalised <= 1) step = 1
  else if (normalised <= 2) step = 2
  else if (normalised <= 5) step = 5
  else step = 10
  step *= magnitude

  const start = Math.floor(min / step) * step
  const end = Math.ceil(max / step) * step

  // Computed by index and rounded to the step's own precision, never by
  // accumulating `value += step`. Accumulation drifts -- a 0.2 step reaches
  // 0.6000000000000001, which renders as "0.6" beside a gridline drawn at a
  // position that is fractionally not 0.6. Rounding here keeps the label and
  // the line describing the same number.
  const decimals = Math.max(0, -Math.floor(Math.log10(step)))
  const count = Math.round((end - start) / step)

  return Array.from({ length: count + 1 }, (_, i) =>
    Number((start + i * step).toFixed(decimals)),
  )
}

/**
 * The vertical domain for a set of series.
 *
 * Anchored at zero whenever the data allows, because bar length is only
 * honest from a zero baseline -- a truncated axis exaggerates small
 * differences into large ones. Negative data gets a two-sided domain instead.
 */
export function valueDomain(values: (number | null)[][]): [number, number] {
  const flat = values.flat().filter((v): v is number => v !== null && Number.isFinite(v))
  if (flat.length === 0) return [0, 1]

  const min = Math.min(...flat)
  const max = Math.max(...flat)

  if (min >= 0) return [0, max === 0 ? 1 : max]
  if (max <= 0) return [min, 0]
  return [min, max]
}

/** Map a value in [domainMin, domainMax] to a pixel position in [bottom, top]. */
export function linearScale(
  domainMin: number,
  domainMax: number,
  rangeMin: number,
  rangeMax: number,
): (value: number) => number {
  const span = domainMax - domainMin
  if (span === 0) return () => rangeMax
  return (value) => rangeMin + ((value - domainMin) / span) * (rangeMax - rangeMin)
}

/**
 * An SVG path for a bar with rounded corners on the data end only.
 *
 * The baseline end stays square: a bar is a measurement from zero, and
 * rounding the foot detaches it from its own baseline. `radius` is clamped so
 * a short bar degrades to a rectangle rather than curling into a lozenge.
 */
export function barPath(
  x: number,
  y: number,
  width: number,
  height: number,
  radius: number,
  direction: 'up' | 'down' = 'up',
): string {
  const r = Math.max(0, Math.min(radius, width / 2, Math.abs(height)))
  if (height <= 0) return ''

  if (direction === 'up') {
    // Top corners rounded, sitting on the baseline at y + height.
    return [
      `M ${x} ${y + height}`,
      `L ${x} ${y + r}`,
      `Q ${x} ${y} ${x + r} ${y}`,
      `L ${x + width - r} ${y}`,
      `Q ${x + width} ${y} ${x + width} ${y + r}`,
      `L ${x + width} ${y + height}`,
      'Z',
    ].join(' ')
  }

  // Negative bar: rounded at the bottom, square where it meets the baseline.
  return [
    `M ${x} ${y}`,
    `L ${x} ${y + height - r}`,
    `Q ${x} ${y + height} ${x + r} ${y + height}`,
    `L ${x + width - r} ${y + height}`,
    `Q ${x + width} ${y + height} ${x + width} ${y + height - r}`,
    `L ${x + width} ${y}`,
    'Z',
  ].join(' ')
}

/** Shorten a long category label so axis text never collides or overflows. */
export function truncateLabel(label: string, maxChars: number): string {
  if (label.length <= maxChars) return label
  return `${label.slice(0, Math.max(1, maxChars - 1))}…`
}
