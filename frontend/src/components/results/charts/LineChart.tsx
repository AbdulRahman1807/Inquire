/**
 * Line chart — a measure over time.
 *
 * A crosshair reads a whole moment at once rather than one mark at a time,
 * which is the question a time series is usually asked: "what was happening
 * in March?", not "what was this one dot?".
 */

import React, { useState } from 'react'
import type { ChartPoint } from '../../../features/visualization/inferChartSpec'
import { CHROME, MARKS, seriesColor, type ChartMode } from '../../../features/visualization/palette'
import { linearScale, niceTicks, truncateLabel, valueDomain } from '../../../features/visualization/scales'
import { formatNumber } from '../../../features/visualization/summarize'
import { ChartFrame, Legend, PLOT_PADDING } from './ChartFrame'
import { ChartTooltip, type TooltipState } from './ChartTooltip'

export interface LineChartProps {
  points: ChartPoint[]
  series: string[]
  mode: ChartMode
  height?: number
}

const WIDTH = 720

/** Dates read better as "3 Mar" than as a full ISO timestamp on an axis. */
function formatDateLabel(label: string): string {
  const parsed = Date.parse(label)
  if (Number.isNaN(parsed)) return label
  return new Date(parsed).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export const LineChart: React.FC<LineChartProps> = ({ points, series, mode, height = 280 }) => {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)
  const chrome = CHROME[mode]

  const [domainMin, domainMax] = valueDomain(points.map((p) => p.values))
  const ticks = niceTicks(domainMin, domainMax)
  const axisMin = ticks[0]
  const axisMax = ticks[ticks.length - 1]

  const plotTop = PLOT_PADDING.top
  const plotBottom = height - PLOT_PADDING.bottom
  const plotLeft = PLOT_PADDING.left
  const plotRight = WIDTH - PLOT_PADDING.right

  const yScale = linearScale(axisMin, axisMax, plotBottom, plotTop)
  const step = points.length > 1 ? (plotRight - plotLeft) / (points.length - 1) : 0
  const xAt = (index: number) =>
    points.length > 1 ? plotLeft + step * index : (plotLeft + plotRight) / 2

  // Show roughly six x labels regardless of point count, so a long series
  // doesn't turn its axis into a smear.
  const labelEvery = Math.max(1, Math.ceil(points.length / 6))

  const tooltip: TooltipState | null =
    hoverIndex === null
      ? null
      : {
          x: xAt(hoverIndex),
          y: plotTop + (plotBottom - plotTop) / 2,
          title: formatDateLabel(points[hoverIndex].label),
          entries: series.map((name, i) => ({
            name,
            value: points[hoverIndex].values[i],
            color: seriesColor(i, mode),
          })),
        }

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${WIDTH} ${height}`}
        className="w-full h-auto"
        role="img"
        aria-label={`Line chart of ${series.join(', ')} over time`}
        onMouseLeave={() => setHoverIndex(null)}
      >
        <ChartFrame
          width={WIDTH}
          height={height}
          mode={mode}
          ticks={ticks}
          yScale={yScale}
          formatTick={formatNumber}
          xLabels={
            <g fontSize={11} fill={chrome.textMuted}>
              {points.map((point, index) =>
                index % labelEvery === 0 ? (
                  <text key={point.label} x={xAt(index)} y={plotBottom + 16} textAnchor="middle">
                    {truncateLabel(formatDateLabel(point.label), 12)}
                  </text>
                ) : null,
              )}
            </g>
          }
        >
          {hoverIndex !== null && (
            <line
              x1={xAt(hoverIndex)}
              x2={xAt(hoverIndex)}
              y1={plotTop}
              y2={plotBottom}
              stroke={chrome.axis}
              strokeWidth={MARKS.gridWidth}
            />
          )}

          {series.map((name, seriesIndex) => {
            const colour = seriesColor(seriesIndex, mode)
            // Break the path at nulls rather than bridging them: a straight
            // line across a gap invents data that was never measured.
            const segments: string[] = []
            let current: string[] = []

            points.forEach((point, index) => {
              const value = point.values[seriesIndex]
              if (value === null) {
                if (current.length) segments.push(current.join(' '))
                current = []
                return
              }
              current.push(`${current.length ? 'L' : 'M'} ${xAt(index)} ${yScale(value)}`)
            })
            if (current.length) segments.push(current.join(' '))

            return (
              <g key={name}>
                {segments.map((d, i) => (
                  <path
                    key={i}
                    d={d}
                    fill="none"
                    stroke={colour}
                    strokeWidth={MARKS.lineWidth}
                    strokeLinejoin="round"
                    strokeLinecap="round"
                  />
                ))}

                {hoverIndex !== null && points[hoverIndex].values[seriesIndex] !== null && (
                  <circle
                    cx={xAt(hoverIndex)}
                    cy={yScale(points[hoverIndex].values[seriesIndex]!)}
                    r={MARKS.markerRadius}
                    fill={colour}
                    stroke={chrome.surface}
                    strokeWidth={MARKS.markerRing}
                  />
                )}
              </g>
            )
          })}

          {/* Invisible hit bands: the pointer should find the nearest moment
              without having to land on a 2px line. */}
          <g>
            {points.map((point, index) => (
              <rect
                key={point.label}
                x={xAt(index) - (step || plotRight - plotLeft) / 2}
                y={plotTop}
                width={step || plotRight - plotLeft}
                height={plotBottom - plotTop}
                fill="transparent"
                onMouseEnter={() => setHoverIndex(index)}
              />
            ))}
          </g>
        </ChartFrame>
      </svg>

      <ChartTooltip state={tooltip} mode={mode} width={WIDTH} height={height} />
      <Legend series={series} mode={mode} />
    </div>
  )
}
