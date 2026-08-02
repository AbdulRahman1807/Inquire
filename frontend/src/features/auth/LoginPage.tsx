import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { AlertCircle, ArrowRight, CheckCircle2, Database, ShieldCheck } from 'lucide-react'
import { Button } from '../../components/ui/Button'
import { TextInput } from '../../components/ui/TextInput'
import { extractErrorMessage } from '../../lib/apiErrors'
import { useAuth } from './useAuth'

type LocationState = {
  from?: {
    pathname?: string
  }
}

export function LoginPage() {
  const { isAuthenticated, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const from = (location.state as LocationState | null)?.from?.pathname ?? '/workspace'
  const sessionExpired = new URLSearchParams(location.search).get('expired') === '1'

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setIsSubmitting(true)

    try {
      await login(email, password)
      navigate(from, { replace: true })
    } catch (nextError) {
      setError(extractErrorMessage(nextError, 'Unable to sign in.'))
    } finally {
      setIsSubmitting(false)
    }
  }

  if (isAuthenticated) {
    return <Navigate replace to="/workspace" />
  }

  return (
    <main className="grid min-h-screen bg-[#05070B] lg:grid-cols-[1.05fr_0.95fr]">
      {/* Hero / brand panel */}
      <section className="relative flex min-h-[42vh] flex-col justify-between overflow-hidden bg-[#05070B] p-8 text-white lg:min-h-screen lg:p-12">
        {/* ambient background: dot grid + glow */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 opacity-[0.35]"
          style={{
            backgroundImage: 'radial-gradient(circle, rgba(255,255,255,0.14) 1px, transparent 1px)',
            backgroundSize: '22px 22px',
          }}
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -left-24 top-1/3 h-[420px] w-[420px] rounded-full bg-[#5B8DFF] opacity-[0.16] blur-[110px]"
        />

        {/* Brand lockup */}
        <div className="relative flex items-center gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-lg border border-white/10 bg-white/[0.04]">
            <ShieldCheck aria-hidden="true" size={20} className="text-[#8AB4FF]" />
          </div>
          <div>
            <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.2em] text-white">Inquire</p>
            <p className="text-sm text-white/45">Module A Platform</p>
          </div>
        </div>

        {/* Headline + terminal signature */}
        <div className="relative max-w-2xl py-12">
          <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-white/15 px-3 py-1 font-mono text-[11px] uppercase tracking-[0.16em] text-white/60">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            Secure data operations
          </p>
          <h1 className="text-4xl font-semibold leading-[1.15] tracking-tight sm:text-5xl">
            Control database access,{' '}
            <span className="bg-gradient-to-r from-[#8AB4FF] to-[#5B8DFF] bg-clip-text text-transparent">
              schema visibility
            </span>
            , and platform governance.
          </h1>
          <p className="mt-5 max-w-xl text-base leading-relaxed text-white/50">
            Inquire gives admins a responsive command center for authentication,
            connections, schema inventory, audit history, users, and roles.
          </p>

          {/* Signature element: live audit terminal */}
          <div className="relative mt-8 max-w-md rounded-lg border border-white/10 bg-black/40 shadow-2xl backdrop-blur-sm">
            <div className="flex items-center gap-1.5 border-b border-white/10 px-4 py-2.5">
              <span className="h-2 w-2 rounded-full bg-white/15" />
              <span className="h-2 w-2 rounded-full bg-white/15" />
              <span className="h-2 w-2 rounded-full bg-white/15" />
              <span className="ml-2 font-mono text-[11px] text-white/35">audit.log</span>
            </div>
            <div className="space-y-2 px-4 py-4 font-mono text-[12.5px] leading-relaxed">
              <p className="text-white/60">
                <span className="text-emerald-400">✓</span> schema.orders <span className="text-white/35">verified</span>
              </p>
              <p className="text-white/60">
                <span className="text-emerald-400">✓</span> role:admin <span className="text-white/35">→ read/write</span>
              </p>
              <p className="text-white/60">
                <span className="text-[#8AB4FF]">●</span> connection pool <span className="text-white/35">12/50 active</span>
              </p>
              <p className="flex items-center gap-1.5 text-white/35">
                <span className="text-[#8AB4FF]">$</span> tail -f audit
                <span className="inline-block h-3 w-[6px] animate-pulse bg-[#8AB4FF]/70" />
              </p>
            </div>
          </div>
        </div>

        {/* Feature row */}
        <div className="relative grid gap-4 border-t border-white/10 pt-6 text-sm sm:grid-cols-3">
          <span className="flex items-center gap-2 text-white/55">
            <CheckCircle2 aria-hidden="true" size={15} className="text-emerald-400" /> Protected routes
          </span>
          <span className="flex items-center gap-2 text-white/55">
            <CheckCircle2 aria-hidden="true" size={15} className="text-emerald-400" /> Live authentication
          </span>
          <span className="flex items-center gap-2 text-white/55">
            <CheckCircle2 aria-hidden="true" size={15} className="text-emerald-400" /> Role aware UI
          </span>
        </div>
      </section>

      {/* Form panel */}
      <section className="flex items-center justify-center bg-[#EEF2F7] p-6">
        <form
          className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-7 shadow-[0_1px_2px_rgba(16,24,40,0.04),0_12px_32px_-12px_rgba(16,24,40,0.10)] dark:border-white/10 dark:bg-[#12141B] dark:shadow-[0_1px_2px_rgba(0,0,0,0.2),0_20px_40px_-20px_rgba(0,0,0,0.6)]"
          onSubmit={handleSubmit}
        >
          <div className="mb-6 grid h-11 w-11 place-items-center rounded-lg bg-[#5B8DFF]/10 text-[#4C6FFF] dark:bg-[#5B8DFF]/15 dark:text-[#8AB4FF]">
            <Database aria-hidden="true" size={22} />
          </div>

          <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-slate-400 dark:text-zinc-500">
            Account access
          </p>
          <h2 className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-950 dark:text-zinc-100">
            Sign in
          </h2>
          <p className="mt-2 text-sm text-slate-500 dark:text-zinc-400">
            Sign in with your Inquire account.
          </p>

          {sessionExpired ? (
            <p className="mt-5 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-800 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-400">
              <AlertCircle aria-hidden="true" size={16} className="mt-0.5 shrink-0" />
              Your session expired. Please sign in again.
            </p>
          ) : null}

          <div className="mt-6 grid gap-4">
            <TextInput
              autoComplete="email"
              label="Email"
              name="email"
              onChange={(event) => setEmail(event.target.value)}
              type="email"
              value={email}
            />
            <TextInput
              autoComplete="current-password"
              label="Password"
              name="password"
              onChange={(event) => setPassword(event.target.value)}
              type="password"
              value={password}
            />
          </div>

          {error ? (
            <p className="mt-4 flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2.5 text-sm text-rose-700 dark:border-rose-500/20 dark:bg-rose-500/10 dark:text-rose-400">
              <AlertCircle aria-hidden="true" size={16} className="mt-0.5 shrink-0" />
              {error}
            </p>
          ) : null}

          <Button
            className="group mt-6 w-full bg-[#4C6FFF] hover:bg-[#3F5FEE] focus-visible:ring-2 focus-visible:ring-[#5B8DFF]/50 dark:bg-[#5B8DFF] dark:hover:bg-[#6C97FF]"
            disabled={isSubmitting}
            type="submit"
          >
            {isSubmitting ? (
              'Signing in...'
            ) : (
              <span className="inline-flex items-center justify-center gap-2">
                Sign in
                <ArrowRight aria-hidden="true" size={16} className="transition-transform group-hover:translate-x-0.5" />
              </span>
            )}
          </Button>

          <p className="mt-5 text-center text-sm text-slate-500 dark:text-zinc-400">
            Don't have an account?{' '}
            <Link
              className="font-semibold text-[#4C6FFF] underline-offset-4 hover:underline dark:text-[#8AB4FF]"
              to="/signup"
            >
              Sign up
            </Link>
          </p>
        </form>
      </section>
    </main>
  )
}