import axios, { type AxiosError } from 'axios'
import { clearSession, loadSession } from '../../features/auth/storage'

const baseURL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

export const httpClient = axios.create({ baseURL })

httpClient.interceptors.request.use((config) => {
  const token = loadSession()?.token
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Endpoints where a 401 is a normal, expected outcome that the caller
// already handles itself -- wrong credentials on login, or boot-time
// session revalidation finding an already-expired token before the user
// was ever "in" the app (AuthProvider's own try/catch covers that). This
// interceptor exists for the gap neither of those covers: a token that
// goes bad *while the user is actively using the app*, which otherwise
// surfaces as a confusing, page-specific error instead of a clean logout.
const SESSION_INDEPENDENT_PATHS = ['/auth/login', '/auth/register', '/auth/me']

httpClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    const url = error.config?.url ?? ''
    const isSessionIndependent = SESSION_INDEPENDENT_PATHS.some((path) => url.includes(path))

    if (error.response?.status === 401 && !isSessionIndependent) {
      clearSession()
      window.location.href = '/login?expired=1'
    }

    return Promise.reject(error)
  },
)
