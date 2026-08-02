/**
 * Grouped column chart — comparing a measure across categories.
 *
 * Length from a zero baseline is the most accurately read encoding there is,
 * which is why this is the default for magnitude and why the domain is
 * anchored at zero in valueDomain() rather than fitted to the data.
 */

import React, { useState } from 'react'
import type { ChartPoint } from '../../../features/visualization/inferChartSpec'
import { CHROME, MARKS, seriesColor, type ChartMode } from '../../../features/visualization/palette'
import { barPath, linearScale, niceTicks, truncateLabel, valueDomain } from '../../../features/visualization/scales'
import { formatNumber } from '../../../features/visualization/summarize'
import { ChartFrame, Legend, PLOT_PADDING } from './ChartFrame'
import { ChartTooltip, type TooltipState } from './ChartTooltip'

export interface BarChartProps {
  points: ChartPoint[]
  series: string[]
  mode: ChartMode
  height?: number
}

const WIDTH = 720

export const BarChart: React.FC<BarChartProps> = ({ points, series, mode, height = 280 }) => {
  const [hover, setHover] = useState<TooltipState | null>(null)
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
  const zeroY = yScale(0)

  const bandWidth = (plotRight - plotLeft) / Math.max(1, points.length)
  // Bars are capped rather than stretched to fill their band: the leftover is
  // air, and air is what stops a chart reading as a wall of blocks.
  const groupWidth = Math.min(
    bandWidth * 0.7,
    MARKS.maxBarThickness * series.length + MARKS.surfaceGap * (series.length - 1),
  )
  const barWidth = Math.max(
    2,
    (groupWidth - MARKS.surfaceGap * (series.length - 1)) / series.length,
  )

  // Only label directly when there is one series and few enough bars that the
  // numbers won't collide. Otherwise the axis and tooltip carry the values --
  // a number on every bar is chaos and goes unread.
  const directLabel = series.length === 1 && points.length <= 8

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${WIDTH} ${height}`}
        className="w-full h-auto"
        role="img"
        aria-label={`Column chart of ${series.join(', ')} by category`}
        onMouseLeave={() => setHover(null)}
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
              {points.map((point, index) => (
                <text
                  key={point.label}
                  x={plotLeft + bandWidth * index + bandWidth / 2}
                  y={plotBottom + 16}
                  textAnchor="middle"
                >
                  {truncateLabel(point.label, Math.max(4, Math.floor(bandWidth / 7)))}
                </text>
              ))}
            </g>
          }
        >
          {points.map((point, pointIndex) => {
            const groupLeft = plotLeft + bandWidth * pointIndex + (bandWidth - groupWidth) / 2

            return (
              <g key={point.label}>
                {point.values.map((value, seriesIndex) => {
                  if (value === null) return null
                  const x = groupLeft + seriesIndex * (barWidth + MARKS.surfaceGap)
                  const valueY = yScale(value)
                  const top = Math.min(valueY, zeroY)
                  const barHeight = Math.abs(valueY - zeroY)

                  return (
                    <path
                      key={series[seriesIndex]}
                      d={barPath(
                        x,
                        top,
                        barWidth,
                        barHeight,
                        MARKS.barCornerRadius,
                        value < 0 ? 'down' : 'up',
                      )}
                      fill={seriesColor(seriesIndex, mode)}
                      onMouseEnter={() =>
                        setHover({
                          x: x + barWidth / 2,
                          y: top,
                          title: point.label,
                          entries: series.map((name, i) => ({
                            name,
                            value: point.values[i],
                            color: seriesColor(i, mode),
                          })),
                        })
                      }
                    />
                  )
                })}

                {directLabel && point.values[0] !== null && (
                  <text
                    x={groupLeft + groupWidth / 2}
                    // The label rides the bar's data end, so a negative bar
                    // labels below its foot rather than back up at the zero
                    // line, where it would read as belonging to the baseline.
                    y={
                      point.values[0]! < 0
                        ? yScale(point.values[0]!) + 14
                        : yScale(point.values[0]!) - 6
                    }
                    textAnchor="middle"
                    fontSize={11}
                    fill={chrome.textSecondary}
                    style={{ fontVariantNumeric: 'tabular-nums' }}
                  >
                    {formatNumber(point.values[0]!)}
                  </text>
                )}
              </g>
            )
          })}
        </ChartFrame>
      </svg>

      <ChartTooltip state={hover} mode={mode} width={WIDTH} height={height} />
      <Legend series={series} mode={mode} />
    </div>
  )
}
