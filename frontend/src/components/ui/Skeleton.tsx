import { cn } from '../../lib/cn'

type SkeletonProps = {
  className?: string
}

/** A pulsing placeholder bar for content that's still loading. */
export function Skeleton({ className }: SkeletonProps) {
  return <div className={cn('animate-pulse rounded-md bg-slate-200 dark:bg-zinc-800', className)} />
}
