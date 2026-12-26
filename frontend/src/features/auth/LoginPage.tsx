import { Brand } from '@/components/layout/Sidebar'
import { useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { AlertCircle, Eye, EyeOff, Loader2, Lock, ArrowRight } from 'lucide-react'
import { Controller, useForm } from 'react-hook-form'
import { Navigate, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/features/auth/useAuth'
import { isDemoMode } from '@/lib/demo'
import { LoginFormSchema, type LoginFormValues } from '@/lib/zod-schemas'

export function LoginPage() {
  const navigate = useNavigate()
  const { isAuthenticated, isInitializing, isLoggingIn, login } = useAuth()
  const [showPassword, setShowPassword] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)

  const {
    register,
    control,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(LoginFormSchema),
    defaultValues: {
      email: '',
      password: '',
      rememberDevice: false,
    },
  })

  if (isInitializing) return null

  if (isAuthenticated) {
    return <Navigate to="/dashboard" replace />
  }

  const busy = isSubmitting || isLoggingIn

  const onSubmit = async (values: LoginFormValues) => {
    setSubmitError(null)
    try {
      await login(values)
      toast.success('Signed in to workspace')
      navigate('/dashboard', { replace: true })
    } catch (error) {
      const message =
        error instanceof Error && error.message
          ? error.message
          : 'Authentication failed. Check your credentials and try again.'
      setSubmitError(message)
      toast.error('Sign in failed')
    }
  }

  return (
    <main className="login-canvas flex min-h-dvh w-full items-center justify-center px-4 py-10">
      <div className="relative w-full max-w-md rounded-2xl border border-slate-700/80 bg-card p-6 shadow-xl sm:p-9">
        <div>
          <div className="flex items-center justify-between">
            <Brand />
            {isDemoMode && <span className="mt-3 text-xs font-semibold text-red-400">DEMO</span>}
          </div>
          <h1 className="mt-8 text-2xl font-bold tracking-tight text-[#f8fafc]">
            Sign in to your workspace
          </h1>
          <p className="mt-1.5 text-sm text-[#94a3b8]">
            Use your authorized account to review project evidence.
          </p>
        </div>

        <form
          onSubmit={(e) => void handleSubmit(onSubmit)(e)}
          noValidate
          className="mt-7 space-y-5"
        >
          {submitError ? (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-[#ef4444]/40 bg-[#ef4444]/10 px-3 py-2.5 text-xs text-[#ef4444]"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{submitError}</span>
            </div>
          ) : null}

          <div className="space-y-1.5">
            <Label htmlFor="login-email" className="text-xs font-medium text-[#f8fafc]">
              Work Email
            </Label>
            <Input
              id="login-email"
              type="email"
              autoComplete="email"
              placeholder="you@organization.com"
              aria-invalid={Boolean(errors.email)}
              className="h-11 border-slate-700 bg-background text-sm text-[#f8fafc] placeholder:text-[#94a3b8]/60 focus-visible:ring-[#22d3ee]"
              {...register('email')}
            />
            {errors.email ? (
              <p role="alert" className="text-xs text-[#ef4444]">
                {errors.email.message}
              </p>
            ) : null}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="login-password" className="text-xs font-medium text-[#f8fafc]">
              Password
            </Label>
            <div className="relative">
              <Input
                id="login-password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                placeholder="••••••••"
                aria-invalid={Boolean(errors.password)}
                className="h-11 border-slate-700 bg-background pr-10 text-sm text-[#f8fafc] placeholder:text-[#94a3b8]/60 focus-visible:ring-[#22d3ee]"
                {...register('password')}
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                className="absolute inset-y-0 right-0 flex w-10 items-center justify-center text-[#94a3b8] transition-colors hover:text-[#f8fafc] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#22d3ee]"
              >
                {showPassword ? (
                  <EyeOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
            {errors.password ? (
              <p role="alert" className="text-xs text-[#ef4444]">
                {errors.password.message}
              </p>
            ) : null}
          </div>

          <div className="flex items-center gap-2 pt-0.5">
            <Controller
              name="rememberDevice"
              control={control}
              render={({ field }) => (
                <Checkbox
                  id="remember-device"
                  checked={field.value}
                  onCheckedChange={(checked) => field.onChange(checked === true)}
                  className="border-[#334155] data-[state=checked]:border-[#22d3ee] data-[state=checked]:bg-[#22d3ee] data-[state=checked]:text-[#090d16]"
                />
              )}
            />
            <Label
              htmlFor="remember-device"
              className="cursor-pointer text-xs font-normal text-[#94a3b8]"
            >
              Remember this device
            </Label>
          </div>

          <Button
            type="submit"
            disabled={busy}
            className="h-11 w-full bg-primary font-semibold text-[#090d16] hover:bg-[#22d3ee]/90 focus-visible:ring-[#22d3ee]"
          >
            {busy ? (
              <>
                <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
                Signing In...
              </>
            ) : (
              <>
                Sign In <ArrowRight aria-hidden="true" />
              </>
            )}
          </Button>
        </form>

        <div className="mt-6 flex items-center justify-center gap-1.5 border-t border-[#1e293b] pt-4 text-xs text-[#94a3b8]">
          <Lock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>Authorized access only</span>
        </div>
      </div>
    </main>
  )
}
