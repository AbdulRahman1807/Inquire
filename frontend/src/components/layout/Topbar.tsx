import { Menu, Search } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { useAuth } from '../../features/auth/useAuth'
import { cn } from '../../lib/cn'
import { navItems } from './navigation'
import { SidebarUserFooter } from './SidebarUserFooter'
import { ThemeToggle } from './ThemeToggle'

type TopbarProps = {
  mobileMenuOpen: boolean
  onNavigate: () => void
  onToggleMobileMenu: () => void
}

export function Topbar({ mobileMenuOpen, onNavigate, onToggleMobileMenu }: TopbarProps) {
  const { hasPermission } = useAuth()
  const visibleNavItems = navItems.filter((item) => hasPermission(item.requiredPermission))

  return (
    <header className="border-b border-slate-200 bg-white/95 backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/95">
      <div className="flex h-16 items-center justify-between gap-3 px-4 sm:px-6">
        <div className="flex min-w-0 flex-1 items-center gap-3">
          <button
            aria-expanded={mobileMenuOpen}
            aria-label="Toggle navigation"
            className="grid h-10 w-10 place-items-center rounded-md text-slate-700 hover:bg-slate-100 lg:hidden dark:text-zinc-300 dark:hover:bg-zinc-800"
            onClick={onToggleMobileMenu}
            type="button"
          >
            <Menu aria-hidden="true" size={20} />
          </button>
          <div className="hidden min-w-0 max-w-md flex-1 items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-500 sm:flex dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-500">
            <Search aria-hidden="true" size={16} />
            <span className="truncate">Search databases, users, roles</span>
          </div>
        </div>
        <div className="flex items-center gap-4">
          <ThemeToggle />
        </div>
      </div>
      {mobileMenuOpen ? (
        <div className="border-t border-slate-200 bg-white p-3 lg:hidden dark:border-zinc-800 dark:bg-zinc-950">
          <nav className="grid gap-1">
            {visibleNavItems.map((item) => (
              <NavLink
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-slate-600 dark:text-zinc-400',
                    isActive && 'bg-cyan-50 text-cyan-800 dark:bg-cyan-500/10 dark:text-cyan-400',
                  )
                }
                key={item.path}
                onClick={onNavigate}
                to={item.path}
              >
                <item.icon aria-hidden="true" size={18} />
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className="mt-3">
            <SidebarUserFooter />
          </div>
        </div>
      ) : null}
    </header>
  )
}
