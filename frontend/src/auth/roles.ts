import {
  BarChart3,
  ClipboardCheck,
  ClipboardList,
  FilePlus2,
  FileSearch,
  Inbox,
  ListChecks,
  ScrollText,
  Settings2,
  ShieldAlert,
  Stamp,
  UserPlus,
  type LucideIcon,
} from 'lucide-react'
import type { Role, User } from '../api/types'
import type { MessageKey } from '../i18n'

export const STAFF_ROLES: Role[] = ['officer', 'supervisor', 'committee', 'siu', 'surveyor', 'admin']
export const DECIDER_ROLES: Role[] = ['officer', 'supervisor', 'committee']
export const REVIEWER_ROLES: Role[] = ['officer', 'supervisor', 'committee', 'siu', 'admin']

export function hasAnyRole(user: User | null | undefined, roles: readonly Role[]): boolean {
  return !!user && user.roles.some((r) => roles.includes(r))
}

export function isStaff(user: User | null | undefined): boolean {
  return hasAnyRole(user, STAFF_ROLES)
}

/** Landing page after login; the first matching role wins for users with several roles. */
const LANDING: [Role, string][] = [
  ['policyholder', '/my/claims'],
  ['officer', '/queue'],
  ['supervisor', '/approvals'],
  ['committee', '/approvals'],
  ['siu', '/siu'],
  ['surveyor', '/surveys'],
  ['admin', '/admin'],
]

export function landingPath(user: User | null | undefined): string {
  if (!user) return '/login'
  for (const [role, path] of LANDING) if (user.roles.includes(role)) return path
  return '/no-access' // signed in, but without any role this app knows (e.g. an SSO account without app roles)
}

export interface NavItem {
  to: string
  label: MessageKey
  icon: LucideIcon
  roles: Role[]
}

/** Menus per role; users see the union (in this order, without duplicates). */
const NAV: NavItem[] = [
  { to: '/my/claims', label: 'nav.myClaims', icon: ClipboardList, roles: ['policyholder'] },
  { to: '/my/claims/new', label: 'nav.newClaim', icon: FilePlus2, roles: ['policyholder'] },
  { to: '/approvals', label: 'nav.approvals', icon: Stamp, roles: ['supervisor', 'committee'] },
  { to: '/queue', label: 'nav.queue', icon: Inbox, roles: ['officer', 'supervisor', 'committee'] },
  { to: '/intake', label: 'nav.intake', icon: UserPlus, roles: ['officer', 'supervisor'] },
  { to: '/siu', label: 'nav.siuQueue', icon: ShieldAlert, roles: ['siu'] },
  { to: '/surveys', label: 'nav.surveys', icon: ClipboardCheck, roles: ['surveyor', 'supervisor'] },
  { to: '/audit-sample', label: 'nav.auditSample', icon: FileSearch, roles: ['supervisor', 'committee'] },
  { to: '/dashboard', label: 'nav.dashboard', icon: BarChart3, roles: ['supervisor', 'committee', 'siu', 'admin'] },
  { to: '/admin/rules', label: 'nav.fraudRules', icon: ListChecks, roles: ['siu'] },
  { to: '/admin/audit', label: 'nav.auditLog', icon: ScrollText, roles: ['supervisor'] },
  { to: '/admin', label: 'nav.admin', icon: Settings2, roles: ['admin'] },
]

export function navFor(user: User | null | undefined): NavItem[] {
  if (!user) return []
  const seen = new Set<string>()
  const items: NavItem[] = []
  for (const item of NAV) {
    if (!item.roles.some((r) => user.roles.includes(r))) continue
    // Admins reach the audit log and rule tables through the admin area.
    if (user.roles.includes('admin') && (item.to === '/admin/audit' || item.to === '/admin/rules')) continue
    if (seen.has(item.to)) continue
    seen.add(item.to)
    items.push(item)
  }
  return items
}
