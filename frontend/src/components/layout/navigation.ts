import {
  Activity,
  Cable,
  Database,
  Gauge,
  History,
  MessageSquare,
  MessagesSquare,
  ShieldCheck,
  Users,
  type LucideIcon,
} from 'lucide-react'

export type NavItem = {
  label: string
  path: string
  icon: LucideIcon
  // Permission code required to see/use this section. Matches the
  // permission the corresponding backend route(s) actually enforce --
  // this is a UI reflection of that, not a separate source of truth.
  requiredPermission: string
}

export const navItems: NavItem[] = [
  { label: 'AI Workspace', path: '/workspace', icon: MessageSquare, requiredPermission: 'ai:chat' },
  { label: 'Conversations', path: '/conversations', icon: MessagesSquare, requiredPermission: 'conversations:read' },
  { label: 'Query History', path: '/history', icon: History, requiredPermission: 'execution:history' },
  { label: 'Dashboard', path: '/dashboard', icon: Gauge, requiredPermission: 'users:read' },
  { label: 'Connections', path: '/connections', icon: Cable, requiredPermission: 'connections:read' },
  { label: 'Schema', path: '/schema', icon: Database, requiredPermission: 'connections:read' },
  { label: 'Audit Logs', path: '/audit-logs', icon: Activity, requiredPermission: 'audit:read' },
  { label: 'Users', path: '/users', icon: Users, requiredPermission: 'users:read' },
  { label: 'Roles', path: '/roles', icon: ShieldCheck, requiredPermission: 'roles:read' },
]
