import type { ReactNode } from 'react'

type PageHeaderProps = {
  title: string
  description: string
  action?: ReactNode
}

export function PageHeader({ title, description, action }: PageHeaderProps) {
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
      <div>
        <h1 className="text-2xl font-semibold text-slate-950 sm:text-3xl dark:text-zinc-100">{title}</h1>
        <p className="mt-2 max-w-2xl text-sm text-slate-600 dark:text-zinc-400">{description}</p>
      </div>
      {action}
    </div>
  )
}
