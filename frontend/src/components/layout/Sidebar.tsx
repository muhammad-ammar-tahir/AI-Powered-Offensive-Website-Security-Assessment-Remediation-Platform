import {
  FileText,
  FolderKanban,
  History,
  LayoutDashboard,
  Radar,
  ShieldCheck,
  ShieldAlert,
  Sparkles,
  GitCompareArrows,
  type LucideIcon,
} from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { cn } from '@/lib/utils'
import type { UserRole } from '@/services/auth.service'

interface NavItem {
  label: string
  to: string
  icon: LucideIcon
  headOnly?: boolean
}

const items: NavItem[] = [
  { label: 'Dashboard', to: '/dashboard', icon: LayoutDashboard },
  { label: 'Projects', to: '/projects', icon: FolderKanban },
  { label: 'Scans', to: '/scans', icon: Radar },
  { label: 'Findings', to: '/findings', icon: ShieldAlert },
  { label: 'Reports', to: '/reports', icon: FileText },
  { label: 'Retesting', to: '/retesting', icon: GitCompareArrows },
  { label: 'AI Settings', to: '/ai-settings', icon: Sparkles, headOnly: true },
  { label: 'Audit Logs', to: '/audit-logs', icon: History, headOnly: true },
]

export function Brand() {
  return (
    <div className="flex items-center gap-3">
      <span className="grid size-10 place-items-center rounded-xl border border-primary/30 bg-primary/10 text-primary">
        <ShieldCheck aria-hidden="true" className="size-6" />
      </span>
      <div className="text-left">
        <div className="text-lg font-bold tracking-[0.14em] leading-tight">AEGIS</div>
        <div className="text-xs text-muted-foreground">Security Operations</div>
      </div>
    </div>
  )
}

export function Sidebar({
  role,
  filter = '',
  onSelect,
}: {
  role?: UserRole | null
  filter?: string
  onSelect?: () => void
}) {
  const visible = items.filter(
    (item) => (!item.headOnly || role === 'head') && item.label.toLowerCase().includes(filter),
  )
  return (
    <nav aria-label="Primary navigation" className="space-y-6">
      {['Workspace', 'Administration'].map((label, i) => {
        const group = visible.filter((item) => Boolean(item.headOnly) === Boolean(i))
        return (
          group.length > 0 && (
            <div key={label}>
              <p className="mb-2 px-3 font-mono text-[11px] tracking-[0.14em] uppercase text-muted-foreground">
                {label}
              </p>
              {group.map(({ label, to, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  onClick={onSelect}
                  className={({ isActive }) =>
                    cn(
                      'mt-1 flex min-h-11 items-center gap-3 rounded-lg border px-3 text-sm font-medium transition-colors',
                      isActive
                        ? 'border-primary/20 bg-primary/10 text-primary'
                        : 'border-transparent text-slate-300 hover:bg-accent hover:text-foreground',
                    )
                  }
                >
                  <Icon className="size-[18px]" aria-hidden="true" />
                  {label}
                </NavLink>
              ))}
            </div>
          )
        )
      })}
    </nav>
  )
}
