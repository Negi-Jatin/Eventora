export const apiOrigin = import.meta.env?.VITE_API_ORIGIN || ''

export async function api(path, { body, token, signal } = {}) {
  const headers = {}
  if (token) headers.Authorization = 'Bearer ' + token
  if (body) headers['Content-Type'] = 'application/json'
  const response = await fetch(apiOrigin + '/api/' + path, {
    method: body ? 'POST' : 'GET', headers, body: JSON.stringify(body), signal,
  })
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

export function matchingEvents(events, filters, now = new Date()) {
  const range = localRange(filters.when, now)
  const search = filters.q?.trim().toLowerCase()
  const matches = events.filter(event => {
    if (filters.free && event.ticket_price_paise !== 0) return false
    if (range) {
      const time = new Date(event.starts_at)
      if (time <= now || time < range.start || time >= range.end) return false
    }
    if (search && ![event.name, event.venue].some(text => text.toLowerCase().includes(search))) return false
    if (filters.category && event.category.toLowerCase() !== filters.category.toLowerCase()) return false
    if (filters.open && !event.seats_available) return false
    if (filters.min && event.ticket_price_paise < Math.round(Number(filters.min) * 100)) return false
    if (filters.max && event.ticket_price_paise > Math.round(Number(filters.max) * 100)) return false
    if (filters.from || filters.to) {
      const date = new Date(event.starts_at).toLocaleDateString('sv-SE', {timeZone: event.time_zone})
      if (filters.from && date < filters.from || filters.to && date > filters.to) return false
    }
    return true
  })
  if (filters.sort === 'low' || filters.sort === 'high') {
    const direction = filters.sort === 'low' ? 1 : -1
    matches.sort((a, b) => direction * (a.ticket_price_paise - b.ticket_price_paise))
  }
  return matches
}
