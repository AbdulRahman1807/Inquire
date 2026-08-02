/**
 * Picks a form for a result set and renders it — or explains why it didn't.
 *
 * The explaining matters. A blank panel reads as a broken feature; "these
 * columns don't compare on a common scale" reads as a considered answer, and
 * points the user at the table, which is always there.
 */

import React, { useMemo } from 'react'
import type { ExecutionResult } from '../../types'
import { useTheme } from '../../features/theme/useTheme'
import { buildPoints, inferChartSpec } from '../../features/visualization/inferChartSpec'
import { BarChart } from './charts/BarChart'
import { LineChart } from './charts/LineChart'
import { StatTile } from './charts/StatTile'
import { BarChartIcon } from '../common/Icons'

export interface ChartPanelProps {
  result: ExecutionResult
}

export const ChartPanel: React.FC<ChartPanelProps> = ({ result }) => {
  const { theme } = useTheme()
  const mode = theme === 'dark' ? 'dark' : 'light'

  const spec = useMemo(
    () => inferChartSpec(result.columns, result.rows),
    [result.columns, result.rows],
  )
  const points = useMemo(() => (spec ? buildPoints(spec, result.rows) : []), [spec, result.rows])

  if (!spec) {
    return (
      <div className="py-12 text-center">
        <BarChartIcon size={28} className="mx-auto text-slate-300 dark:text-zinc-700" />
        <p className="mt-3 text-sm text-slate-600 dark:text-zinc-400">
          These results don&apos;t have an obvious chart.
        </p>
        <p className="mt-1 text-xs text-slate-500 dark:text-zinc-500 max-w-md mx-auto">
          A chart needs a measure to plot and something to plot it against — a date, or a
          category that repeats. The table view has everything.
        </p>
      </div>
    )
  }

  if (spec.form === 'stat') {
    const column = spec.valueColumns[0]
    const raw = result.rows[0]?.[column]
    return <StatTile label={column} value={typeof raw === 'number' ? raw : Number(raw) || null} />
  }

  const Chart = spec.form === 'line' ? LineChart : BarChart

  return (
    <div className="pt-2">
      <Chart points={points} series={spec.valueColumns} mode={mode} />

      {/* Anything the chart left out is said plainly. A silently truncated
          chart is a chart that lies about the size of its own data. */}
      {(spec.truncatedTo || spec.droppedSeries) && (
        <p className="mt-3 text-xs text-slate-500 dark:text-zinc-500">
          {spec.truncatedTo && (
            <>Showing the {spec.truncatedTo} largest of {new Set(result.rows.map((r) => String(r[spec.labelColumn!]))).size} categories. </>
          )}
          {spec.droppedSeries && (
            <>
              Not plotted: {spec.droppedSeries.join(', ').replace(/_/g, ' ')} — beyond four series
              colours stop being reliably distinguishable.
            </>
          )}
        </p>
      )}
    </div>
  )
}
