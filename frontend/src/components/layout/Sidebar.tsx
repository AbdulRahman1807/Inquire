import { NavLink } from 'react-router-dom'
import { Shield } from 'lucide-react'
import { useAuth } from '../../features/auth/useAuth'
import { cn } from '../../lib/cn'
import { navItems } from './navigation'
import { SidebarUserFooter } from './SidebarUserFooter'

export function Sidebar() {
  const { hasPermission } = useAuth()
  const visibleNavItems = navItems.filter((item) => hasPermission(item.requiredPermission))

  return (
    <aside className="hidden h-full w-64 flex-col border-r border-slate-200 bg-white px-3 py-4 lg:flex dark:border-zinc-800 dark:bg-zinc-900">
      <div className="mb-5 flex items-center gap-2.5 px-2">
        <div className="grid h-9 w-9 place-items-center rounded-lg bg-cyan-700 text-white dark:bg-cyan-500 dark:text-zinc-950">
          <Shield aria-hidden="true" size={18} />
        </div>
        <div>
          <p className="text-sm font-semibold uppercase tracking-wide text-cyan-700 dark:text-cyan-400">Inquire</p>
        </div>
      </div>
      <nav className="grid content-start gap-0.5 overflow-y-auto">
        {visibleNavItems.map((item) => (
          <NavLink
            className={({ isActive }) =>
              cn(
                'flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-950 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100',
                isActive && 'bg-cyan-50 text-cyan-800 dark:bg-cyan-500/10 dark:text-cyan-400',
              )
            }
            key={item.path}
            to={item.path}
          >
            <item.icon aria-hidden="true" size={17} />
            {item.label}
          </NavLink>
        ))}
      </nav>
      <div className="flex-1" />
      <SidebarUserFooter />
    </aside>
  )
}
