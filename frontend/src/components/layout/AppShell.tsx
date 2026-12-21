import { Outlet } from 'react-router-dom'

import { Sidebar } from '@/components/layout/Sidebar'
import { TopBar } from '@/components/layout/TopBar'
import { useAuth } from '@/features/auth'

export function AppShell() {
  const { currentUser } = useAuth()

  return (
    <div className="flex min-h-screen bg-[#090d16] text-[#f8fafc]">
      <Sidebar role={currentUser?.role ?? null} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar user={currentUser} />
        <main className="mx-auto w-full max-w-[1440px] flex-1 p-4 sm:p-6">
          <Outlet key={`${currentUser?.id}:${currentUser?.role}`} />
        </main>
      </div>
    </div>
  )
}
