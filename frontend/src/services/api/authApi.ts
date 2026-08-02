import type { BackendToken, BackendUser } from '../../types/moduleA'
import { httpClient } from './httpClient'

export type LoginInput = {
  email: string
  password: string
}

export type RegisterInput = {
  fullName: string
  email: string
  password: string
}

/**
 * Real backend auth calls. Deliberately low-level: HTTP in, backend shapes
 * out, nothing else. Storing the session, adapting to AppUser, and
 * navigating all belong to AuthProvider, not here.
 */

async function login(input: LoginInput): Promise<BackendToken> {
  // POST /auth/login is an OAuth2PasswordRequestForm endpoint -- it expects
  // form-encoded data with a "username" field (treated as email server-side),
  // not JSON.
  const body = new URLSearchParams()
  body.set('username', input.email)
  body.set('password', input.password)

  const response = await httpClient.post<BackendToken>('/auth/login', body, {
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
  })
  return response.data
}

async function register(input: RegisterInput): Promise<BackendUser> {
  const response = await httpClient.post<BackendUser>('/auth/register', {
    email: input.email,
    full_name: input.fullName,
    password: input.password,
  })
  return response.data
}

async function getCurrentUser(token?: string): Promise<BackendUser> {
  // Accepts an explicit token for the moment right after login/register,
  // before anything has been persisted to storage for the interceptor to
  // pick up. Boot-time revalidation omits it and relies on the interceptor,
  // since the token is already in storage by then.
  const config = token ? { headers: { Authorization: `Bearer ${token}` } } : undefined
  const response = await httpClient.get<BackendUser>('/auth/me', config)
  return response.data
}

export const authApi = { login, register, getCurrentUser }
