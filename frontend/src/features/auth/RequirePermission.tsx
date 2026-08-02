import { Outlet } from 'react-router-dom'
import { ShieldAlert } from 'lucide-react'
import { useAuth } from './useAuth'

type RequirePermissionProps = {
  code: string
}

/**
 * Route-level backstop for the nav filtering in Sidebar/Topbar. Those hide
 * links a user can't use, but a stale bookmark or a manually-typed URL can
 * still land directly on a route -- this catches that case with a clean
 * explanation instead of letting the page render and hit a raw 403 from
 * the API it depends on.
 */
export function RequirePermission({ code }: RequirePermissionProps) {
  const { hasPermission } = useAuth()

  if (!hasPermission(code)) {
    return (
      <div className="grid min-h-[60vh] place-items-center p-6 text-center">
        <div className="max-w-sm space-y-3">
          <div className="mx-auto grid h-12 w-12 place-items-center rounded-full bg-rose-50 text-rose-600 dark:bg-rose-500/10 dark:text-rose-400">
            <ShieldAlert aria-hidden="true" size={24} />
          </div>
          <h2 className="text-lg font-semibold text-slate-950 dark:text-zinc-100">Access restricted</h2>
          <p className="text-sm text-slate-600 dark:text-zinc-400">
            Your role doesn't include the <span className="font-mono text-xs">{code}</span> permission
            needed for this page. Ask an administrator if you believe this is a mistake.
          </p>
        </div>
      </div>
    )
  }

  return <Outlet />
}
