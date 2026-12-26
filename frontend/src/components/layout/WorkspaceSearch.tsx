import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { FolderKanban, Search, Menu } from 'lucide-react'
import {
  Dialog,
  DialogContent,
  DialogTrigger,
  DialogTitle,
  DialogDescription,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { queryKeys } from '@/lib/query-keys'
import { projectsService } from '@/services/projects.service'
import type { UserRole } from '@/services/auth.service'
import { Sidebar } from './Sidebar'

export function WorkspaceSearch({ role }: { role?: UserRole }) {
  const [open, setOpen] = useState(false)
  const [term, setTerm] = useState('')
  const filter = term.trim().toLowerCase()
  const projects = useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: () => projectsService.list(),
    enabled: open,
    retry: false,
  })
  const matches = projects.data?.filter((p) =>
    [p.name, p.url].some((text) => text.toLowerCase().includes(filter)),
  )
  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if (
        (event.ctrlKey || event.metaKey) &&
        event.key.toLowerCase() === 'k' &&
        !document.querySelector('[role="dialog"],[role="alertdialog"]')
      ) {
        event.preventDefault()
        setOpen(true)
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [])
  function change(next: boolean) {
    setOpen(next)
    if (!next) setTerm('')
  }
  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger asChild>
        <button
          type="button"
          aria-label="Search projects and pages"
          aria-keyshortcuts="Control+k Meta+k"
          className="flex h-10 items-center gap-2 rounded-lg border bg-background px-3 text-sm text-muted-foreground hover:border-primary/50 hover:text-foreground lg:w-64"
        >
          <Menu className="size-5 lg:hidden" aria-hidden="true" />
          <Search className="hidden size-4 lg:block" aria-hidden="true" />
          <span className="hidden lg:inline">Search workspace</span>
          <kbd className="ml-auto hidden rounded border px-1.5 text-xs lg:inline">Ctrl K</kbd>
        </button>
      </DialogTrigger>
      <DialogContent className="max-h-[85dvh] grid-cols-1 overflow-auto p-5 sm:max-w-lg">
        <DialogTitle>Search workspace</DialogTitle>
        <DialogDescription className="sr-only">
          Find pages and projects you can access.
        </DialogDescription>
        <Input
          aria-label="Search workspace"
          placeholder="Page, project or URL"
          value={term}
          onChange={(event) => setTerm(event.target.value)}
        />
        <Sidebar role={role} filter={filter} onSelect={() => change(false)} />
        <div className="min-w-0 border-t pt-4">
          <p className="mb-2 px-3 text-xs text-muted-foreground">Authorized projects</p>
          {projects.isError ? (
            <button onClick={() => void projects.refetch()}>Projects unavailable. Retry</button>
          ) : projects.isFetching ? (
            <p role="status">Loading projects…</p>
          ) : matches?.length ? (
            matches.map((project) => (
              <Link
                key={project.id}
                className="flex items-center gap-3 rounded-lg p-3 hover:bg-accent"
                to={'/projects/' + encodeURIComponent(project.id)}
                onClick={() => change(false)}
              >
                <FolderKanban className="size-4 shrink-0 text-primary" aria-hidden="true" />
                <span className="min-w-0 break-words">
                  {project.name}
                  <span className="block truncate font-mono text-xs text-muted-foreground">
                    {project.url}
                  </span>
                </span>
              </Link>
            ))
          ) : (
            <p className="px-3 text-sm">No matching projects</p>
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}
