import type { ReactNode } from 'react'
import { ShieldOff } from 'lucide-react'
import { Link, Navigate, Outlet, useLocation } from 'react-router-dom'

import { Button } from '@/components/ui/button'
import { useAuth } from '@/features/auth'
import type { UserRole } from '@/types/domain'

interface ProtectedRouteProps {
  requiredRole?: UserRole
  children?: ReactNode
}

function ForbiddenView() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center p-6 text-center">
      <div className="w-full max-w-md rounded-xl border border-[#1e293b] bg-[#0f172a] p-6">
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-lg border border-[#ef4444]/40 bg-[#ef4444]/15 text-[#ef4444]">
          <ShieldOff className="h-5 w-5" aria-hidden="true" />
        </div>
        <p className="mt-4 font-mono text-xs font-medium uppercase tracking-wider text-[#ef4444]">
          403 · Insufficient Role
        </p>
        <h1 className="mt-1.5 text-lg font-semibold text-[#f8fafc]">Access restricted</h1>
        <p className="mt-1.5 text-sm text-[#94a3b8]">
          This section is restricted to the Head of Security. Contact your security lead if you
          require elevated access.
        </p>
        <Button asChild className="mt-5 bg-[#22d3ee] text-[#090d16] hover:bg-[#22d3ee]/90">
          <Link to="/dashboard">Return to Dashboard</Link>
        </Button>
      </div>
    </div>
  )
}

export function ProtectedRoute({ requiredRole, children }: ProtectedRouteProps) {
  const location = useLocation()
  const { currentUser, isAuthenticated, isInitializing } = useAuth()

  if (isInitializing) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#090d16] text-xs text-[#94a3b8]">
        Verifying session…
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  if (requiredRole === 'head' && currentUser?.role !== 'head') {
    return <ForbiddenView />
  }

  return children ? <>{children}</> : <Outlet />
}
