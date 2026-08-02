/**
 * What the result set looks like, in numbers and plain sentences.
 *
 * The observations are deliberately dull and deliberately few. This layer
 * knows the shape of the data and nothing about the business, so it reports
 * emptiness, blanks and dominance — facts it can actually support. An
 * "insight" it can't stand behind is worse than no insight, because someone
 * will act on it.
 */

import React, { useMemo } from 'react'
import type { ExecutionResult } from '../../types'
import {
  buildObservations,
  formatNumber,
  summariseColumns,
} from '../../features/visualization/summarize'
import { InfoIcon } from '../common/Icons'

export interface InsightsPanelProps {
  result: ExecutionResult
  /** True when the row cap trimmed the result — makes every figure a sample. */
  truncated?: boolean
}

const ROLE_LABEL: Record<string, string> = {
  numeric: 'number',
  temporal: 'date',
  categorical: 'text',
  boolean: 'true/false',
  unusable: 'empty',
}

export const InsightsPanel: React.FC<InsightsPanelProps> = ({ result, truncated = false }) => {
  const summaries = useMemo(
    () => summariseColumns(result.columns, result.rows),
    [result.columns, result.rows],
  )
  const observations = useMemo(
    () => buildObservations(summaries, result.rows.length, truncated),
    [summaries, result.rows.length, truncated],
  )

  return (
    <div className="pt-2 space-y-5">
      {observations.length > 0 && (
        <ul className="space-y-2">
          {observations.map((note) => (
            <li
              key={note}
              className="flex items-start gap-2 text-sm text-slate-700 dark:text-zinc-300"
            >
              <InfoIcon
                size={15}
                className="mt-0.5 shrink-0 text-cyan-600 dark:text-cyan-400"
              />
              <span>{note}</span>
            </li>
          ))}
        </ul>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {summaries.map(({ profile, detail }) => (
          <div
            key={profile.name}
            className="rounded-lg border border-slate-200 p-3 dark:border-zinc-800"
          >
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-xs font-medium text-slate-800 truncate dark:text-zinc-200">
                {profile.name.replace(/_/g, ' ')}
              </span>
              <span className="text-[10px] uppercase tracking-wide text-slate-400 dark:text-zinc-600 shrink-0">
                {ROLE_LABEL[profile.role] ?? profile.role}
              </span>
            </div>

            {detail?.kind === 'numeric' && (
              <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-[11px]">
                <Stat label="min" value={formatNumber(detail.min)} />
                <Stat label="max" value={formatNumber(detail.max)} />
                <Stat label="mean" value={formatNumber(detail.mean)} />
                <Stat label="sum" value={formatNumber(detail.sum)} />
              </dl>
            )}

            {detail?.kind === 'category' && (
              <dl className="mt-2 space-y-1 text-[11px]">
                <Stat label="distinct" value={formatNumber(detail.distinctCount)} />
                <Stat
                  label="most common"
                  value={`${detail.topValue} (${formatNumber(detail.topCount)})`}
                />
              </dl>
            )}

            {profile.nullCount > 0 && (
              <p className="mt-2 text-[11px] text-slate-500 dark:text-zinc-500">
                {formatNumber(profile.nullCount)} blank
              </p>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

const Stat: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div className="flex items-baseline justify-between gap-2 min-w-0">
    <dt className="text-slate-500 dark:text-zinc-500 shrink-0">{label}</dt>
    <dd
      className="text-slate-800 dark:text-zinc-200 truncate text-right"
      style={{ fontVariantNumeric: 'tabular-nums' }}
    >
      {value}
    </dd>
  </div>
)
