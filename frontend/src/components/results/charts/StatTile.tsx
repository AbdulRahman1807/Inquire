/**
 * A single number, presented as a number.
 *
 * "How many open work orders are there?" returns one row and one value. The
 * honest rendering of that is the figure itself — a one-bar bar chart adds
 * an axis, a baseline and a category label to say nothing the number didn't.
 *
 * Proportional figures, not tabular: tabular alignment is for columns that
 * must line up vertically, and a lone hero figure has nothing to line up with.
 */

import React from 'react'
import { formatNumber } from '../../../features/visualization/summarize'

export interface StatTileProps {
  label: string
  value: number | null
}

export const StatTile: React.FC<StatTileProps> = ({ label, value }) => (
  <div className="py-10 text-center">
    <div className="text-xs uppercase tracking-wide text-slate-500 dark:text-zinc-500">
      {label.replace(/_/g, ' ')}
    </div>
    <div className="mt-2 text-5xl font-semibold text-slate-900 dark:text-zinc-50">
      {value === null ? '—' : formatNumber(value)}
    </div>
  </div>
)
