import { useQuery } from '@tanstack/react-query'
import { Outlet } from 'react-router-dom'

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
    <p role="status" className="px-4 py-2 text-sm text-slate-300 sm:px-6">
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
    <div className="flex min-h-screen bg-[#090d16] text-[#f8fafc]">
      <Sidebar role={currentUser?.role ?? null} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar user={currentUser} />
        {import.meta.env.VITE_RELEASE === 'true' && <ReleasePolicy />}
        <main className="mx-auto w-full max-w-[1440px] flex-1 p-4 sm:p-6">
          <Outlet key={`${currentUser?.id}:${currentUser?.role}`} />
        </main>
      </div>
    </div>
  )
}
