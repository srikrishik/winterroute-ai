const BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(status, payload) {
    super(payload?.error?.message || `Request failed (HTTP ${status})`)
    this.status = status
    this.payload = payload
  }
}

export async function request(path, { body, method = body === undefined ? 'GET' : 'POST', signal } = {}) {
  // Local SAM can spend time creating a container before the handler starts.
  const timeout = AbortSignal.timeout(60000)
  const response = await fetch(BASE + path, {
    method, signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  let payload = null
  try { payload = await response.json() } catch { /* gateway may return plain text */ }
  if (!response.ok || !payload) throw new ApiError(response.status, payload)
  return payload
}

export function pathWith(path, query) {
  const params = new URLSearchParams(Object.entries(query).filter(([, value]) => value !== undefined && value !== ''))
  return params.size ? `${path}?${params}` : path
}

export const LOCAL_TZ = 'Asia/Kolkata'
export function ist(value, short = false) {
  if (!value) return 'Unavailable'
  return new Intl.DateTimeFormat('en-IN', { timeZone: LOCAL_TZ, ...(short ? {} : { day: '2-digit', month: 'short' }),
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(value)) + ' IST'
}
export function toInput(value = new Date(Date.now() + 20 * 60000)) {
  return new Date(new Date(value).getTime() + 330 * 60000).toISOString().slice(0, 16)
}
export const toUTC = value => new Date(value + ':00+05:30').toISOString()
export const num = (n, digits = 0) => Number.isFinite(n) ?
  (Math.abs(n) < .5 * 10 ** -digits ? 0 : n).toLocaleString('en-IN', { maximumFractionDigits: digits }) : '—'
export const minutes = seconds => Number.isFinite(seconds) ? `${num(seconds / 60, 1)} min` : 'Unavailable'
export const percent = value => Number.isFinite(value) ? `${num(value * 100, 1)}%` : '—'
export const km = metres => Number.isFinite(metres) ? `${num(metres / 1000, 1)} km` : '—'
