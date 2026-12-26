import { Fragment } from 'react'
import { WorkspaceSearch } from './WorkspaceSearch'
import { ChevronDown, LogOut } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'

import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from '@/components/ui/breadcrumb'
import { isDemoMode } from '@/lib/demo'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useAuth } from '@/features/auth'
import type { User } from '@/types/domain'

const SEGMENT_LABELS: Record<string, string> = {
  details: 'Project details',
  scope: 'Authorized scope',
  config: 'Assessment settings',
  review: 'Review',
  retest: 'Compare batches',
  dashboard: 'Dashboard',
  projects: 'Projects',
  new: 'Register Project',
  scans: 'Scans',
  findings: 'Findings',
  reports: 'Reports',
  retesting: 'Retest & Verification',
  'ai-settings': 'AI Settings',
  'audit-logs': 'Audit Logs',
}

function getInitials(name: string | undefined): string {
  if (!name) return '—'
  const parts = name.trim().split(/\s+/)
  return parts
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('')
}

interface TopBarProps {
  user: User | null
}

export function TopBar({ user }: TopBarProps) {
  const { logout } = useAuth()
  const { pathname } = useLocation()
  const segments = pathname.split('/').filter(Boolean)

  const roleLabel =
    user?.role === 'head' ? 'Head of Security' : user?.role === 'developer' ? 'Developer' : 'Guest'

  return (
    <header className="sticky top-0 z-30 flex min-h-16 gap-3 items-center justify-between border-b bg-sidebar/95 backdrop-blur px-4 py-2 sm:px-6 xl:px-8">
      <div className="hidden min-w-0 lg:block">
        <Breadcrumb>
          <BreadcrumbList>
            {segments.length === 0 ? (
              <BreadcrumbItem>
                <BreadcrumbPage className="text-[#f8fafc]">Dashboard</BreadcrumbPage>
              </BreadcrumbItem>
            ) : (
              segments.map((segment, index) => {
                const href =
                  index === 0 && segment === 'retest'
                    ? '/retesting'
                    : '/' + segments.slice(0, index + 1).join('/')
                const label = SEGMENT_LABELS[segment] ?? 'Details'
                const isLast = index === segments.length - 1

                return (
                  <Fragment key={href}>
                    {index > 0 && <BreadcrumbSeparator className="text-[#334155]" />}
                    <BreadcrumbItem>
                      {isLast ? (
                        <BreadcrumbPage className="font-medium text-[#f8fafc]">
                          {label}
                        </BreadcrumbPage>
                      ) : (
                        <BreadcrumbLink asChild className="text-[#94a3b8] hover:text-[#f8fafc]">
                          <Link to={href}>{label}</Link>
                        </BreadcrumbLink>
                      )}
                    </BreadcrumbItem>
                  </Fragment>
                )
              })
            )}
          </BreadcrumbList>
        </Breadcrumb>
      </div>
      <WorkspaceSearch role={user?.role} />
      <span className="mr-auto text-sm font-semibold tracking-widest lg:hidden">AEGIS</span>

      <div className="flex items-center gap-2 lg:ml-auto">
        {isDemoMode && (
          <Badge className="border border-[#ef4444]/40 bg-[#ef4444]/15 text-[11px] font-semibold uppercase tracking-wider text-[#ef4444]">
            DEMO
          </Badge>
        )}

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              aria-label="User menu"
              className="flex items-center gap-2.5 rounded-lg border border-[#1e293b] bg-[#090d16] px-2.5 py-1.5 text-left transition-colors hover:border-[#22d3ee]/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#22d3ee]"
            >
              <Avatar className="h-7 w-7 border border-[#1e293b]">
                <AvatarFallback className="bg-[#162033] text-xs font-medium text-[#22d3ee]">
                  {getInitials(user?.name)}
                </AvatarFallback>
              </Avatar>
              <div className="hidden max-w-44 truncate sm:block">
                <p className="truncate text-xs font-medium leading-tight text-[#f8fafc]">
                  {user?.name ?? '—'}
                </p>
                <p className="text-[11px] leading-tight text-[#94a3b8]">{roleLabel}</p>
              </div>
              <ChevronDown className="size-4 text-muted-foreground" aria-hidden="true" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent
            align="end"
            className="w-52 break-words border-[#1e293b] bg-[#0f172a] text-[#f8fafc]"
          >
            <DropdownMenuLabel className="font-normal">
              <p className="text-sm font-medium">{user?.name ?? '—'}</p>
              <p className="text-xs text-[#94a3b8]">{user?.email ?? '—'}</p>
            </DropdownMenuLabel>
            <DropdownMenuSeparator className="bg-[#1e293b]" />
            <DropdownMenuItem
              onClick={logout}
              className="cursor-pointer text-[#ef4444] focus:bg-[#ef4444]/10 focus:text-[#ef4444]"
            >
              <LogOut className="mr-2 h-4 w-4" aria-hidden="true" />
              Sign out
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  )
}
