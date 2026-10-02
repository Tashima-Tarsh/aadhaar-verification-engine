import axios from 'axios'

function getCookie(name: string): string | null {
  if (typeof document === 'undefined') return null
  const prefix = `${name}=`
  const entry = document.cookie
    .split('; ')
    .find((row) => row.startsWith(prefix))
  return entry ? decodeURIComponent(entry.slice(prefix.length)) : null
}

function csrfHeaders(): Record<string, string> {
  const token = getCookie('id_csrf')
  return token ? { 'X-CSRF-Token': token } : {}
}

const api = axios.create({
  baseURL: '/api/v1',
  withCredentials: true,
})

api.interceptors.request.use((config) => {
  const method = (config.method || 'get').toLowerCase()
  if (['post', 'put', 'patch', 'delete'].includes(method)) {
    config.headers = config.headers || {}
    const token = getCookie('id_csrf')
    if (token) config.headers['X-CSRF-Token'] = token
  }
  return config
})

let refreshPromise: Promise<unknown> | null = null

api.interceptors.response.use(
  (res) => res,
  async (err) => {
    const original = err.config
    const url = String(original?.url || '')
    const authRequest = url.includes('/auth/browser-login') || url.includes('/auth/browser-refresh')

    if (err.response?.status === 401 && original && !original._retry && !authRequest) {
      original._retry = true
      try {
        if (!refreshPromise) refreshPromise = axios.post(
          '/api/v1/auth/browser-refresh',
          null,
          {
            withCredentials: true,
            headers: csrfHeaders(),
          },
        ).finally(() => { refreshPromise = null })
        await refreshPromise
        return api(original)
      } catch {
        if (typeof window !== 'undefined') {
          window.location.assign('/login')
        }
      }
    }
    return Promise.reject(err)
  }
)

export { csrfHeaders }
export default api
