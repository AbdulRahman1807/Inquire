import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { Database, ShieldCheck } from 'lucide-react'
import { Button } from '../../components/ui/Button'
import { TextInput } from '../../components/ui/TextInput'
import { extractErrorMessage } from '../../lib/apiErrors'
import { useAuth } from './useAuth'

export function SignupPage() {
  const { isAuthenticated, register } = useAuth()
  const navigate = useNavigate()
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')

    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }

    setIsSubmitting(true)
    try {
      await register(fullName, email, password)
      navigate('/workspace', { replace: true })
    } catch (nextError) {
      setError(extractErrorMessage(nextError, 'Unable to create your account.'))
    } finally {
      setIsSubmitting(false)
    }
  }

  if (isAuthenticated) {
    return <Navigate replace to="/workspace" />
  }

  return (
    <main className="grid min-h-screen bg-slate-950 lg:grid-cols-[1.1fr_0.9fr]">
      <section className="flex min-h-[42vh] flex-col justify-between bg-cyan-800 p-8 text-white lg:min-h-screen lg:p-12">
        <div className="flex items-center gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-lg bg-white/15">
            <ShieldCheck aria-hidden="true" size={22} />
          </div>
          <div>
            <p className="text-sm font-semibold uppercase tracking-wide">Inquire</p>
            <p className="text-sm text-cyan-100">Module A Platform</p>
          </div>
        </div>
        <div className="max-w-2xl py-12">
          <p className="mb-4 inline-flex rounded-full bg-white/10 px-3 py-1 text-sm text-cyan-50">
            Get started
          </p>
          <h1 className="text-4xl font-semibold tracking-normal sm:text-5xl">
            Create your account to manage connections, schema, and access.
          </h1>
          <p className="mt-5 max-w-xl text-base text-cyan-50">
            Inquire gives admins a responsive command center for authentication,
            connections, schema inventory, audit history, users, and roles.
          </p>
        </div>
        <div className="grid gap-3 text-sm text-cyan-50 sm:grid-cols-3">
          <span className="rounded-md bg-white/10 p-3">Protected routes</span>
          <span className="rounded-md bg-white/10 p-3">Live authentication</span>
          <span className="rounded-md bg-white/10 p-3">Role aware UI</span>
        </div>
      </section>
      <section className="flex items-center justify-center bg-slate-50 p-6 dark:bg-zinc-950">
        <form
          className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm dark:border-zinc-800 dark:bg-zinc-900"
          onSubmit={handleSubmit}
        >
          <div className="mb-6 grid h-12 w-12 place-items-center rounded-lg bg-cyan-50 text-cyan-800 dark:bg-cyan-500/10 dark:text-cyan-400">
            <Database aria-hidden="true" size={24} />
          </div>
          <h2 className="text-2xl font-semibold text-slate-950 dark:text-zinc-100">Create your account</h2>
          <p className="mt-2 text-sm text-slate-600 dark:text-zinc-400">
            Sign up to start managing your organization's data access.
          </p>
          <div className="mt-6 grid gap-4">
            <TextInput
              autoComplete="name"
              label="Full name"
              name="fullName"
              onChange={(event) => setFullName(event.target.value)}
              type="text"
              value={fullName}
            />
            <TextInput
              autoComplete="email"
              label="Email"
              name="email"
              onChange={(event) => setEmail(event.target.value)}
              type="email"
              value={email}
            />
            <TextInput
              autoComplete="new-password"
              label="Password"
              minLength={8}
              name="password"
              onChange={(event) => setPassword(event.target.value)}
              type="password"
              value={password}
            />
            <TextInput
              autoComplete="new-password"
              label="Confirm password"
              minLength={8}
              name="confirmPassword"
              onChange={(event) => setConfirmPassword(event.target.value)}
              type="password"
              value={confirmPassword}
            />
          </div>
          {error ? (
            <p className="mt-4 rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-400">{error}</p>
          ) : null}
          <Button className="mt-6 w-full" disabled={isSubmitting} type="submit">
            {isSubmitting ? 'Creating account...' : 'Create account'}
          </Button>
          <p className="mt-4 text-center text-sm text-slate-600 dark:text-zinc-400">
            Already have an account?{' '}
            <Link className="font-semibold text-cyan-800 hover:underline dark:text-cyan-400" to="/login">
              Sign in
            </Link>
          </p>
        </form>
      </section>
    </main>
  )
}
