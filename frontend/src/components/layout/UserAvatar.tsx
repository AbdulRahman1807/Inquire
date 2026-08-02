import { cn } from '../../lib/cn'

type UserAvatarProps = {
  name?: string | null
  size?: 'sm' | 'md'
  className?: string
}

function initialsFrom(name?: string | null): string {
  if (!name) return '?'
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

const sizes = {
  sm: 'h-8 w-8 text-xs',
  md: 'h-10 w-10 text-sm',
}

export function UserAvatar({ name, size = 'md', className }: UserAvatarProps) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        'grid shrink-0 place-items-center rounded-full bg-cyan-600 font-semibold text-white dark:bg-cyan-500 dark:text-zinc-950',
        sizes[size],
        className,
      )}
    >
      {initialsFrom(name)}
    </div>
  )
}
