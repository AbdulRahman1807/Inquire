import { LogOut } from 'lucide-react'
import { useAuth } from '../../features/auth/useAuth'
import { UserAvatar } from './UserAvatar'

export function SidebarUserFooter() {
  const { user, logout } = useAuth()

  return (
    <div className="flex items-center gap-3 border-t border-slate-200 px-2 pt-4 dark:border-zinc-800">
      <UserAvatar name={user?.name} size="sm" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-slate-950 dark:text-zinc-100">{user?.name}</p>
        <p className="truncate text-xs text-slate-500 dark:text-zinc-500">{user?.role}</p>
      </div>
      <button
        aria-label="Sign out"
        className="grid h-9 w-9 shrink-0 place-items-center rounded-md text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 dark:text-zinc-500 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
        onClick={logout}
        type="button"
      >
        <LogOut aria-hidden="true" size={18} />
      </button>
    </div>
  )
}
