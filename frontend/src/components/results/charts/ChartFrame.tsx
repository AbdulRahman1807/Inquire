/**
 * The chrome every plot shares: grid, axes, ticks, legend.
 *
 * Pulled out so a bar chart and a line chart cannot drift into looking like
 * two different products. Everything here is recessive by design -- hairline
 * gridlines one step off the surface, muted tick text, no dashes. The data is
 * the only thing allowed to be loud.
 */

import React from 'react'
import { CHROME, MARKS, seriesColor, type ChartMode } from '../../../features/visualization/palette'

export const PLOT_PADDING = { top: 16, right: 16, bottom: 40, left: 56 }

export interface ChartFrameProps {
  width: number
  height: number
  mode: ChartMode
  ticks: number[]
  yScale: (value: number) => number
  formatTick: (value: number) => string
  /** Rendered under the plot; each chart type positions its own x labels. */
  xLabels?: React.ReactNode
  children: React.ReactNode
}

export const ChartFrame: React.FC<ChartFrameProps> = ({
  width,
  height,
  mode,
  ticks,
  yScale,
  formatTick,
  xLabels,
  children,
}) => {
  const chrome = CHROME[mode]
  const plotRight = width - PLOT_PADDING.right
  const baselineY = height - PLOT_PADDING.bottom

  return (
    <>
      {/* Gridlines first, so every mark draws over them. */}
      <g aria-hidden="true">
        {ticks.map((tick) => {
          const y = yScale(tick)
          const isBaseline = tick === 0
          return (
            <line
              key={tick}
              x1={PLOT_PADDING.left}
              x2={plotRight}
              y1={y}
              y2={y}
              stroke={isBaseline ? chrome.axis : chrome.gridline}
              strokeWidth={MARKS.gridWidth}
            />
          )
        })}
        <line
          x1={PLOT_PADDING.left}
          x2={plotRight}
          y1={baselineY}
          y2={baselineY}
          stroke={chrome.axis}
          strokeWidth={MARKS.gridWidth}
        />
      </g>

      {/* Y tick labels. Tabular figures so the column aligns vertically. */}
      <g fontSize={11} fill={chrome.textMuted} style={{ fontVariantNumeric: 'tabular-nums' }}>
        {ticks.map((tick) => (
          <text
            key={tick}
            x={PLOT_PADDING.left - 8}
            y={yScale(tick)}
            textAnchor="end"
            dominantBaseline="middle"
          >
            {formatTick(tick)}
          </text>
        ))}
      </g>

      {children}

      {xLabels}
    </>
  )
}

export interface LegendProps {
  series: string[]
  mode: ChartMode
}

/**
 * Always present for two or more series; absent for one.
 *
 * A legend is the dependable identity channel -- a reader should never have
 * to match colours from memory. With a single series there is nothing to tell
 * apart, so a one-swatch box would just restate the heading and cost space.
 *
 * The swatch carries the colour and the text stays in an ink token: a light
 * categorical hue is illegible as text on either surface.
 */
export const Legend: React.FC<LegendProps> = ({ series, mode }) => {
  if (series.length < 2) return null

  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1.5 mt-3">
      {series.map((name, index) => (
        <li key={name} className="flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block rounded-sm"
            style={{
              width: 10,
              height: 10,
              backgroundColor: seriesColor(index, mode),
            }}
          />
          <span className="text-[11px] text-slate-600 dark:text-zinc-400">
            {name.replace(/_/g, ' ')}
          </span>
        </li>
      ))}
    </ul>
  )
}
