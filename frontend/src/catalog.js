export const apiOrigin = import.meta.env?.VITE_API_ORIGIN || ''

export async function api(path, { body, token, signal, method } = {}) {
  const headers = {}
  if (token) headers.Authorization = 'Bearer ' + token
  const multipart = body instanceof FormData
  if (body && !multipart) headers['Content-Type'] = 'application/json'
  const response = await fetch(apiOrigin + '/api/' + path, {
    method: method || (body ? 'POST' : 'GET'), headers, body: multipart ? body : JSON.stringify(body), signal,
  })
  if (response.status === 204) return null
  const result = await response.json().catch(() => null)
  if (!response.ok || !result) {
    const detail = result?.detail
    const message = typeof detail === 'string' ? detail : detail?.[0]?.msg
    const error = new Error(message || 'Could not reach Eventora. Please try again.')
    error.status = response.status
    throw error
  }
  return result
}

export function money(paise) {
  if (paise === 0) return 'Free'
  return '₹' + (paise / 100).toLocaleString('en-IN', {minimumFractionDigits: paise % 100 ? 2 : 0})
}

export function eventDate(event, withTime = false) {
  return new Date(event.starts_at).toLocaleString('en-GB', {
    timeZone: event.time_zone, weekday: 'short', day: 'numeric', month: 'short',
    ...(withTime && {hour: 'numeric', minute: '2-digit', hour12: true, timeZoneName: 'short'}),
  })
}

function localRange(when, now) {
  if (!['today','tomorrow','weekend'].includes(when)) return null
  const weekend = when === 'weekend'
  const offset = weekend ? (now.getDay() ? 6 - now.getDay() : 0) : Number(when === 'tomorrow')
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset)
  const end = new Date(start)
  end.setDate(start.getDate() + (weekend && start.getDay() === 6 ? 2 : 1))
  return {start, end}
}

export const pageSize = 12

export function searchParams(filters, offset = 0, now = new Date()) {
  const params = new URLSearchParams({limit:pageSize, offset, include_meta:true})
  if (filters.q?.trim()) params.set('q', filters.q.trim())
  if (filters.category) params.set('category', filters.category)
  if (filters.open) params.set('available_only', 'true')
  if (filters.sort === 'low') params.set('sort', 'price_asc')
  if (filters.sort === 'high') params.set('sort', 'price_desc')
  if (filters.min) params.set('min_price_paise', Math.round(Number(filters.min) * 100))
  if (filters.free) params.set('max_price_paise', 0)
  else if (filters.max) params.set('max_price_paise', Math.round(Number(filters.max) * 100))

  const range = localRange(filters.when, now)
  const start = range?.start || (filters.from && new Date(filters.from + 'T00:00:00'))
  const end = range?.end || (filters.to && new Date(filters.to + 'T00:00:00'))
  if (start) params.set('starts_from', start.toISOString())
  if (end) {
    if (!range) end.setDate(end.getDate() + 1)
    params.set('starts_before', end.toISOString())
  }
  return params
}
