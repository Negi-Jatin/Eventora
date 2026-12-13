import { api } from './catalog.js'

const size = 6

export function historyPath(status, offset) {
  const query = new URLSearchParams({limit:size + 1, offset})
  if (status) query.set('status', status)
  return 'bookings/me?' + query
}

export function mergePage(previous, rows, offset) {
  const items = new Map(previous.map(item => [item.id, item]))
  const page = rows.slice(0, size)
  for (const item of page) items.set(item.id, item)
  return {items:[...items.values()], offset:offset + page.length, more:rows.length > size}
}

export function bookingActions(item, now = Date.now()) {
  const active = !item.event.cancelled_at && Date.parse(item.event.starts_at) > now
  return {
    cancel:active && item.display_status === 'confirmed' && item.can_cancel,
    again:active && item.display_status === 'booking_cancelled',
    view:active && ['confirmed','booking_cancelled'].includes(item.display_status),
  }
}

export function unitPrice(item) {
  return item.total_price_paise / item.ticket_count
}

export async function cancelBooking(item, token, request = api) {
  return request('bookings/' + item.id + '/cancel', {token, body:{}})
}

export function cancellationMessage(status) {
  if (status === 404 || status === 409) return 'Booking changed or unavailable. Check its latest status.'
  if (status === 422) return 'Cancellation was rejected. Please check your booking.'
  return 'Couldn’t confirm cancellation. Check your latest bookings before trying again.'
}
