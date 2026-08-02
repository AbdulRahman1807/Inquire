/**
 * Chart colour tokens.
 *
 * These are not chosen by eye. The categorical slots are a validated palette:
 * every adjacent pair clears a colour-vision-deficiency separation threshold
 * and a normal-vision floor, in both modes, against this app's actual chart
 * surfaces (white and zinc-900) rather than against some generic backdrop --
 * contrast only means anything relative to the surface a mark is drawn on.
 *
 * Two rules matter more than the values:
 *
 * 1. **Slots are assigned in fixed order and never cycled.** A ninth series
 *    does not get a generated ninth hue; generated hues are indistinguishable
 *    from existing ones under CVD. The tail folds into "Other" instead --
 *    see inferChartSpec, which caps series before it ever gets here.
 *
 * 2. **Colour follows the entity, not its rank.** Slots are handed out by
 *    stable column order, so filtering or re-sorting never repaints a series.
 *    A reader who learned "revenue is blue" keeps that.
 *
 * Known and accepted: on the light surface, `aqua` (2.82:1) and `yellow`
 * (2.17:1) sit below 3:1. The mitigation is the relief rule -- a chart whose
 * colours are low-contrast must ship visible labels or a table view. The
 * results panel always offers the table, and legends are always present for
 * multi-series charts, so identity is never carried by colour alone.
 */

export type ChartMode = 'light' | 'dark'

/**
 * Categorical hues, in assignment order. Blue first because a single-series
 * chart -- by far the common case here -- should look calm and deliberate.
 */
const CATEGORICAL: Record<ChartMode, readonly string[]> = {
  light: ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#4a3aa7', '#e34948'],
  dark: ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#008300', '#9085e9', '#e66767'],
}

/**
 * Chrome and ink. Text never wears a series colour: a light categorical hue
 * is illegible as text, and identity is meant to come from a coloured mark
 * *beside* the label, not from tinting the label itself.
 */
export const CHROME: Record<ChartMode, {
  surface: string
  gridline: string
  axis: string
  textPrimary: string
  textSecondary: string
  textMuted: string
}> = {
  light: {
    surface: '#ffffff',
    gridline: '#e1e0d9',
    axis: '#c3c2b7',
    textPrimary: '#0b0b0b',
    textSecondary: '#52514e',
    textMuted: '#898781',
  },
  dark: {
    // zinc-900, the card background the results panel actually renders on.
    surface: '#18181b',
    gridline: '#2c2c2a',
    axis: '#383835',
    textPrimary: '#ffffff',
    textSecondary: '#c3c2b7',
    textMuted: '#898781',
  },
}

/** The colour for series *index* (0-based), in fixed slot order. */
export function seriesColor(index: number, mode: ChartMode): string {
  const slots = CATEGORICAL[mode]
  // Clamping rather than wrapping is deliberate: a cycled colour silently
  // claims two different series are the same thing. Callers cap the series
  // count long before this, so reaching the clamp is a bug, not a fallback.
  return slots[Math.min(index, slots.length - 1)]
}

/** How many series may share one chart before the tail must fold into "Other". */
export const MAX_SERIES = 4

/**
 * Mark geometry, fixed across every chart so they read as one system.
 * The two "gap" values are the whole separation mechanism -- marks are never
 * given a border, because a stroke adds ink that isn't data.
 */
export const MARKS = {
  /** Bars are capped, never stretched to fill their band; the leftover is air. */
  maxBarThickness: 24,
  /** Surface-coloured gap between touching marks. */
  surfaceGap: 2,
  barCornerRadius: 4,
  lineWidth: 2,
  /** Markers are ≥8px across so they stay hittable for hover. */
  markerRadius: 4,
  markerRing: 2,
  gridWidth: 1,
} as const
