import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { findingsService as service } from '@/services/findings.service'

export function RemediationPanel({
  project,
  finding,
  user,
  manage,
}: {
  project: string
  finding: string
  user: string
  manage: boolean
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const tasks = useQuery({
    queryKey: ['remediation', project, finding, user],
    queryFn: () => service.listRemediationTasks(project, finding),
    retry: false,
    gcTime: 0,
  })
  const members = useQuery({
    queryKey: ['remediation-members', project, user],
    queryFn: () => service.remediationMembers(project),
    enabled: manage,
    retry: false,
    gcTime: 0,
  })
  const row = tasks.data?.[0]
  const task = row && 'revision' in row ? row : undefined
  async function save(action: () => Promise<unknown>) {
    setBusy(true)
    setError(false)
    try {
      await action()
      await tasks.refetch()
    } catch {
      setError(true)
    } finally {
      setBusy(false)
    }
  }
  function reload() {
    setError(false)
    void tasks.refetch()
    if (manage) void members.refetch()
  }
  if (tasks.isError) return <Button onClick={reload}>Retry loading remediation</Button>
  if (!tasks.data) return <p>Loading remediation…</p>
  return (
    <>
      <h2>Remediation</h2>
      <p>Task approval leaves finding verification separate.</p>
      {task ? (
        <>
          <p>
            {task.assignee
              ? (members.data?.find((m) => m.id === task.assignee)?.name ??
                (task.assignee === user ? 'You' : task.assignee))
              : 'Member unavailable · reassignment required'}{' '}
            · {task.status.replaceAll('_', ' ')} · {task.progress}%
          </p>
          <p>
            Due {task.dueDate} {task.overdue ? '· Overdue' : ''}
          </p>
          <p>{task.rationale}</p>
          {task.assignee === user && !['approved', 'awaiting_review'].includes(task.status) && (
            <form
              key={task.revision}
              onSubmit={(e) => {
                e.preventDefault()
                const n = Number(new FormData(e.currentTarget).get('progress'))
                void save(() => service.updateRemediation(project, finding, task.revision, n))
              }}
            >
              <label>
                Progress (100 submits for review)
                <Input
                  type="number"
                  required
                  min={0}
                  max={100}
                  name="progress"
                  defaultValue={task.progress}
                />
              </label>
              <Button disabled={busy}>Save progress</Button>
            </form>
          )}
          {manage &&
            task.assignee &&
            task.assignee !== user &&
            task.status === 'awaiting_review' && (
              <div className="flex flex-wrap gap-2">
                {(['approved', 'changes_requested'] as const).map((decision) => (
                  <Button
                    key={decision}
                    disabled={busy}
                    onClick={() =>
                      void save(() =>
                        service.updateRemediation(project, finding, task.revision, decision),
                      )
                    }
                  >
                    {decision === 'approved' ? 'Approve task' : 'Request changes'}
                  </Button>
                ))}
              </div>
            )}
        </>
      ) : (
        <p>No task assigned.</p>
      )}
      {manage &&
        (members.isError ? (
          <Button onClick={reload}>Retry loading members</Button>
        ) : members.data?.length ? (
          <form
            key={task?.revision ?? 0}
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault()
              const fields = new FormData(e.currentTarget)
              void save(() =>
                service.assign(project, finding, String(fields.get('owner')), {
                  expectedRevision: task?.revision ?? 0,
                  dueDate: String(fields.get('due')),
                  rationale: String(fields.get('reason')),
                }),
              )
            }}
          >
            <label>
              Task owner{' '}
              <select
                required
                className="rounded border border-slate-700 bg-slate-900 p-2"
                name="owner"
                defaultValue={task?.assignee ?? ''}
              >
                <option value="">Choose a member</option>
                {members.data.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Due date (UTC)
              <Input name="due" required type="date" defaultValue={task?.dueDate} />
            </label>
            <label>
              Assignment rationale
              <Input name="reason" required maxLength={500} defaultValue={task?.rationale} />
            </label>
            <Button disabled={busy}>{task ? 'Reassign and reset progress' : 'Assign task'}</Button>
          </form>
        ) : (
          <p>{members.isLoading ? 'Checking membership…' : 'No active project members.'}</p>
        ))}
      {error && (
        <p role="alert">
          Task could not be saved. Check membership and reload before retrying.{' '}
          <Button onClick={reload}>Reload task</Button>
        </p>
      )}
    </>
  )
}
