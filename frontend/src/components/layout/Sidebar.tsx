import {
  FileText,
  FolderKanban,
  History,
  LayoutDashboard,
  Radar,
  Shield,
  ShieldAlert,
  Sparkles,
  type LucideIcon,
} from 'lucide-react'
import { NavLink } from 'react-router-dom'

import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'
import type { UserRole } from '@/services/auth.service'

interface NavItem {
  label: string
  to: string
  icon: LucideIcon
  headOnly?: boolean
}

const NAV_ITEMS: NavItem[] = [
  { label: 'Dashboard', to: '/dashboard', icon: LayoutDashboard },
  { label: 'Projects', to: '/projects', icon: FolderKanban },
  { label: 'Scans', to: '/scans', icon: Radar },
  { label: 'Findings', to: '/findings', icon: ShieldAlert },
  { label: 'Reports', to: '/reports', icon: FileText },
  { label: 'AI Settings', to: '/ai-settings', icon: Sparkles, headOnly: true },
  { label: 'Audit Logs', to: '/audit-logs', icon: History, headOnly: true },
]

interface SidebarProps {
  role?: UserRole | null
}

export function Sidebar({ role }: SidebarProps) {
  const visibleItems = NAV_ITEMS.filter((item) => !item.headOnly || role === 'head')

  return (
    <aside
      aria-label="Primary navigation"
      className="flex w-[68px] shrink-0 flex-col border-r border-[#1e293b] bg-[#0f172a] transition-[width] duration-200 lg:w-[240px]"
    >
      <div className="flex h-16 items-center gap-3 border-b border-[#1e293b] px-4">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[#22d3ee]/30 bg-[#22d3ee]/10 text-[#22d3ee]">
          <Shield className="h-5 w-5" aria-hidden="true" />
        </div>
        <span className="hidden truncate text-sm font-semibold tracking-tight text-[#f8fafc] lg:block">
          AI Security Platform
        </span>
      </div>

      <nav className="flex-1 space-y-1 p-2.5">
        {visibleItems.map((item) => {
          const Icon = item.icon
          return (
            <Tooltip key={item.to}>
              <TooltipTrigger asChild>
                <NavLink
                  to={item.to}
                  className={({ isActive }) =>
                    cn(
                      'flex items-center justify-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#22d3ee] lg:justify-start',
                      isActive
                        ? 'border border-[#22d3ee]/30 bg-[#22d3ee]/10 text-[#22d3ee]'
                        : 'border border-transparent text-[#94a3b8] hover:bg-[#162033] hover:text-[#f8fafc]',
                    )
                  }
                >
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span className="hidden truncate lg:inline">{item.label}</span>
                </NavLink>
              </TooltipTrigger>
              <TooltipContent side="right" className="lg:hidden">
                {item.label}
              </TooltipContent>
            </Tooltip>
          )
        })}
      </nav>
    </aside>
  )
}
