import { useMutation } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import type { AuthResponse, AuthUser } from '../api'
import { api, clearToken, getToken, jsonBody, setAuthToken, setToken } from '../api'

interface AuthWindowProps {
  registrationOpen: boolean
  adminTokenConfigured: boolean
  onAuthenticated: (user: AuthUser | null) => void
}

export function AuthWindow({ registrationOpen, adminTokenConfigured, onAuthenticated }: AuthWindowProps) {
  const [mode, setMode] = useState<'login' | 'register'>(registrationOpen ? 'register' : 'login')
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showAdminToken, setShowAdminToken] = useState(false)
  const [adminToken, setAdminToken] = useState(getToken())
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setMode(registrationOpen ? 'register' : 'login')
  }, [registrationOpen])

  const submit = useMutation({
    mutationFn: () => {
      if (mode === 'register' && registrationOpen) {
        return api<AuthResponse>('/api/auth/register', jsonBody('POST', { email, password, name: name.trim() || null }))
      }
      return api<AuthResponse>('/api/auth/login', jsonBody('POST', { email, password }))
    },
    onSuccess: (res) => {
      setError(null)
      clearToken()
      setAuthToken(res.token)
      onAuthenticated(res.user)
    },
    onError: (e: Error) => {
      setError(e.message)
    },
  })

  const switchMode = (next: 'login' | 'register') => {
    setMode(next)
    setError(null)
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <div className="card w-full max-w-md p-6 space-y-5" role="dialog" aria-labelledby="auth-title">
        <div className="space-y-1">
          <div className="text-xs font-medium uppercase tracking-wide muted">TikTok Shop · Live GMV</div>
          <h1 id="auth-title" className="text-xl font-semibold">
            {mode === 'login' ? 'Sign in' : 'Create account'}
          </h1>
          <p className="muted text-sm">
            {mode === 'login'
              ? 'Sign in with the owner account stored in SQLite.'
              : 'Create the owner account for this dashboard. Signup closes automatically afterwards.'}
          </p>
        </div>

        {registrationOpen && (
          <div className="grid grid-cols-2 gap-2" role="tablist" aria-label="Authentication mode">
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'login'}
              className={`btn ${mode === 'login' ? 'btn-active' : ''}`}
              onClick={() => switchMode('login')}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'register'}
              className={`btn ${mode === 'register' ? 'btn-active' : ''}`}
              onClick={() => switchMode('register')}
            >
              Create account
            </button>
          </div>
        )}

        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault()
            setError(null)
            submit.mutate()
          }}
        >
          {mode === 'register' && (
            <label className="block space-y-1">
              <span className="text-sm font-medium">Name (optional)</span>
              <input
                type="text"
                className="btn w-full"
                placeholder="Your name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                autoComplete="name"
              />
            </label>
          )}

          <label className="block space-y-1">
            <span className="text-sm font-medium">Email</span>
            <input
              type="email"
              required
              className="btn w-full"
              placeholder="you@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
              autoFocus
            />
          </label>

          <label className="block space-y-1">
            <span className="text-sm font-medium">Password</span>
            <div className="flex gap-2">
              <input
                type={showPassword ? 'text' : 'password'}
                required
                minLength={mode === 'register' ? 6 : 1}
                className="btn flex-1"
                placeholder={mode === 'register' ? 'At least 6 characters' : 'Enter password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
              />
              <button
                type="button"
                className="btn"
                onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
              >
                {showPassword ? 'Hide' : 'Show'}
              </button>
            </div>
          </label>

          {error && (
            <div className="text-sm p-2.5 rounded-lg" style={{ background: 'var(--warning-bg)', color: 'var(--critical)' }}>
              {error}
            </div>
          )}

          <button className="btn btn-active w-full font-medium" type="submit" disabled={submit.isPending}>
            {submit.isPending
              ? mode === 'login'
                ? 'Signing in…'
                : 'Creating account…'
              : mode === 'login'
                ? 'Sign in'
                : 'Create account'}
          </button>
        </form>

        {adminTokenConfigured && (
          <div className="pt-2 border-t" style={{ borderColor: 'var(--border)' }}>
            <button
              type="button"
              className="text-xs muted underline cursor-pointer"
              onClick={() => setShowAdminToken((v) => !v)}
            >
              {showAdminToken ? 'Hide admin token option' : 'Use ADMIN_TOKEN instead'}
            </button>
            {showAdminToken && (
              <form
                className="flex gap-2 mt-2"
                onSubmit={(e) => {
                  e.preventDefault()
                  setToken(adminToken.trim())
                  onAuthenticated(null)
                }}
              >
                <input
                  type="password"
                  className="btn flex-1"
                  placeholder="ADMIN_TOKEN"
                  value={adminToken}
                  onChange={(e) => setAdminToken(e.target.value)}
                />
                <button className="btn" type="submit" disabled={!adminToken.trim()}>
                  Use token
                </button>
              </form>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
