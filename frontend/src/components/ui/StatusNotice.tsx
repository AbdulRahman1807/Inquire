import { AlertCircle, Loader2 } from 'lucide-react'

type StatusNoticeProps = {
  error?: string
  isLoading?: boolean
}

export function StatusNotice({ error, isLoading }: StatusNoticeProps) {
  if (error) {
    return (
      <div
        role="alert"
        className="flex items-center gap-2 rounded-md border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-500/20 dark:bg-rose-500/10 dark:text-rose-400"
      >
        <AlertCircle aria-hidden="true" size={16} />
        {error}
      </div>
    )
  }

  if (isLoading) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex items-center gap-2 rounded-md border border-slate-200 bg-white px-4 py-3 text-sm text-slate-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400"
      >
        <Loader2 aria-hidden="true" className="animate-spin" size={16} />
        Loading data
      </div>
    )
  }

  return null
}
