import type { ReactNode } from 'react'
import { Skeleton } from './Skeleton'

type DataTableProps = {
  headers: string[]
  children: ReactNode
  /** Shows shimmering placeholder rows instead of children while true. */
  isLoading?: boolean
  /** Number of placeholder rows to render while loading. */
  skeletonRows?: number
}

export function DataTable({ headers, children, isLoading = false, skeletonRows = 5 }: DataTableProps) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full divide-y divide-slate-200 text-left text-sm dark:divide-zinc-800">
        <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500 dark:bg-zinc-900/60 dark:text-zinc-500">
          <tr>
            {headers.map((header) => (
              <th className="whitespace-nowrap px-5 py-3 font-semibold" key={header} scope="col">
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 bg-white dark:divide-zinc-800 dark:bg-zinc-900">
          {isLoading
            ? Array.from({ length: skeletonRows }).map((_, rowIndex) => (
                <tr key={rowIndex}>
                  {headers.map((header) => (
                    <td className="px-5 py-4" key={header}>
                      <Skeleton className="h-4 w-full max-w-32" />
                    </td>
                  ))}
                </tr>
              ))
            : children}
        </tbody>
      </table>
    </div>
  )
}
