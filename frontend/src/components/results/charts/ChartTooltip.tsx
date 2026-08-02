/**
 * Hover readout.
 *
 * An SVG chart in a browser is an interactive object, so this ships by
 * default rather than as an enhancement. It is also what lets the marks stay
 * unlabelled: direct labels work precisely because they are sparing, and the
 * values they omit have to be reachable somewhere.
 *
 * Positioned in HTML over the SVG rather than inside it, so the text wraps,
 * inherits the app's font, and is never clipped by the plot's viewBox.
 */

import React from 'react'
import { CHROME, type ChartMode } from '../../../features/visualization/palette'
import { formatNumber } from '../../../features/visualization/summarize'

export interface TooltipEntry {
  name: string
  value: number | null
  color: string
}

export interface TooltipState {
  /** Anchor in the SVG's own coordinate space. */
  x: number
  y: number
  title: string
  entries: TooltipEntry[]
}

export interface ChartTooltipProps {
  state: TooltipState | null
  mode: ChartMode
  /** The SVG viewBox dimensions, so the anchor can be expressed as a percentage. */
  width: number
  height: number
}

export const ChartTooltip: React.FC<ChartTooltipProps> = ({ state, mode, width, height }) => {
  if (!state) return null

  const chrome = CHROME[mode]
  const leftPct = (state.x / width) * 100
  const topPct = (state.y / height) * 100

  // Flip across the anchor near the right edge so the panel never runs off.
  const flip = leftPct > 65

  return (
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-none absolute z-10 rounded-lg border px-2.5 py-2 shadow-lg text-xs"
      style={{
        left: `${leftPct}%`,
        top: `${topPct}%`,
        transform: `translate(${flip ? 'calc(-100% - 10px)' : '10px'}, -50%)`,
        backgroundColor: chrome.surface,
        borderColor: mode === 'dark' ? 'rgba(255,255,255,0.10)' : 'rgba(11,11,11,0.10)',
        color: chrome.textPrimary,
        maxWidth: 220,
      }}
    >
      <div className="font-medium mb-1 break-words" style={{ color: chrome.textPrimary }}>
        {state.title}
      </div>
      <ul className="space-y-0.5">
        {state.entries.map((entry) => (
          <li key={entry.name} className="flex items-center justify-between gap-3">
            <span className="flex items-center gap-1.5 min-w-0">
              <span
                aria-hidden="true"
                className="inline-block shrink-0 rounded-sm"
                style={{ width: 8, height: 8, backgroundColor: entry.color }}
              />
              <span className="truncate" style={{ color: chrome.textSecondary }}>
                {entry.name.replace(/_/g, ' ')}
              </span>
            </span>
            <span
              className="shrink-0 font-medium"
              style={{ color: chrome.textPrimary, fontVariantNumeric: 'tabular-nums' }}
            >
              {entry.value === null ? '—' : formatNumber(entry.value)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}
