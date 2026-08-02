import type { ReactNode } from 'react'

type PageContainerProps = {
  children: ReactNode
}

/**
 * Padding/max-width wrapper for "document style" admin pages (Dashboard,
 * Users, Roles, Connections, Audit Logs, Schema Explorer). AppLayout's
 * <main> is deliberately unpadded so full-bleed pages (Workspace,
 * Conversations, Query History) can use its whole height/width -- pages
 * that want the classic padded/centered look opt in via this instead.
 */
export function PageContainer({ children }: PageContainerProps) {
  return <div className="mx-auto grid w-full max-w-7xl gap-6 px-4 py-6 sm:px-6 lg:px-8">{children}</div>
}
