import { FolderKanban } from 'lucide-react'
import type { Project } from '@/types/domain'

interface Props {
  projects: Project[]
  project?: Project
  label?: string
  placeholder?: string
  disabled?: boolean
  onSelect: (id: string) => void
}

export function ProjectPicker({
  projects,
  project,
  label = 'Project',
  placeholder = 'Choose project',
  disabled,
  onSelect,
}: Props) {
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-4 rounded-xl border bg-card p-4">
      <FolderKanban className="hidden size-5 text-primary sm:block" aria-hidden="true" />
      <label className="flex min-w-0 flex-1 flex-wrap items-center gap-3 text-sm font-medium">
        {label}
        <select
          className="min-w-0 max-w-full flex-1 basis-48 truncate rounded-lg border border-slate-700 bg-background px-3 py-2 sm:max-w-sm"
          value={project?.id ?? ''}
          disabled={disabled}
          onChange={(e) => onSelect(e.target.value)}
        >
          <option value="">{placeholder}</option>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </label>
      {project && (
        <span className="max-w-full truncate font-mono text-xs text-muted-foreground">
          {project.environment} · {project.url}
        </span>
      )}
    </div>
  )
}
