import { useQuery } from '@tanstack/react-query'
import { Outlet } from 'react-router-dom'

import { Brand } from '@/components/layout/Brand'
import { Sidebar } from '@/components/layout/Sidebar'
import { TopBar } from '@/components/layout/TopBar'
import { useAuth } from '@/features/auth'
import { apiClient } from '@/lib/api-client'

function ReleasePolicy() {
  const policy = useQuery({
    queryKey: ['release-capabilities'],
    retry: false,
    queryFn: async () => {
      const { data } = await apiClient.get<Record<string, boolean>>('/capabilities')
      return (
        data.local_only === true &&
        data.network_testing === false &&
        data.scan_jobs === false &&
        data.external_ai === false
      )
    },
  })
  return (
    <p
      role="status"
      className="border-b border-primary/15 bg-primary/5 px-4 py-2 text-xs leading-5 text-cyan-100 sm:px-8"
    >
      {policy.isPending
        ? 'Checking local capabilities…'
        : policy.isSuccess && policy.data
          ? 'Local reporting only. Network testing, scan jobs and external AI are disabled.'
          : 'Local restrictions could not be verified.'}
    </p>
  )
}

export function AppShell() {
  const { currentUser } = useAuth()

  return (
    <div className="workspace flex min-h-screen bg-background text-foreground">
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 overflow-y-auto border-r bg-sidebar px-4 lg:block xl:w-64">
        <div className="px-2 py-6">
          <Brand />
        </div>
        <Sidebar role={currentUser?.role} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar user={currentUser} />
        {import.meta.env.VITE_RELEASE === 'true' && <ReleasePolicy />}
        <main className="mx-auto w-full max-w-[1440px] flex-1 min-w-0 p-4 sm:p-6 xl:p-8">
          <Outlet key={`${currentUser?.id}:${currentUser?.role}`} />
        </main>
      </div>
    </div>
  )
}
