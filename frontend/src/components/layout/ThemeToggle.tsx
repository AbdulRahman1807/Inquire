import { Moon, Sun } from 'lucide-react'
import { useTheme } from '../../features/theme/useTheme'
import { cn } from '../../lib/cn'

export function ThemeToggle() {
  const { theme, toggleTheme } = useTheme()
  const isDark = theme === 'dark'

  return (
    <button
      aria-checked={isDark}
      aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
      className={cn(
        'relative inline-flex h-8 w-14 shrink-0 items-center rounded-full border transition-colors',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-500',
        isDark ? 'border-zinc-700 bg-zinc-800' : 'border-slate-200 bg-slate-100',
      )}
      onClick={toggleTheme}
      role="switch"
      type="button"
    >
      <span
        className={cn(
          'grid h-6 w-6 place-items-center rounded-full shadow-sm transition-transform',
          isDark ? 'translate-x-[30px] bg-zinc-950 text-cyan-400' : 'translate-x-1 bg-white text-amber-500',
        )}
      >
        {isDark ? <Moon aria-hidden="true" size={13} /> : <Sun aria-hidden="true" size={13} />}
      </span>
    </button>
  )
}
