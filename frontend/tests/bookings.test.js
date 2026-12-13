import assert from 'node:assert/strict'
import test from 'node:test'
import { historyPath, mergePage, bookingActions, unitPrice, cancelBooking, cancellationMessage } from '../src/bookings.js'

const booking = {
  id:'one', display_status:'confirmed', can_cancel:true, ticket_count:2, total_price_paise:259800,
  event:{id:'show', starts_at:'2031-01-01T00:00:00Z', cancelled_at:null},
}
const now = Date.parse('2030-01-01T00:00:00Z')

test('distinguishes stale bookings, rejected input and an unknown outcome', () => {
  for (const code of [404,409]) assert.match(cancellationMessage(code), /latest status/)
  assert.match(cancellationMessage(422), /rejected/)
  for (const code of [undefined,503]) assert.match(cancellationMessage(code), /confirm cancellation/)
})

test('request seven rows to show six and use backend status filters', () => {
  assert.equal(historyPath('', 0), 'bookings/me?limit=7&offset=0')
  for (const status of ['started','confirmed','event_cancelled','booking_cancelled']) {
    assert.equal(historyPath(status, 6), 'bookings/me?limit=7&offset=6&status=' + status)
  }
})

test('deduplicate by booking ID, not event ID, and keep server offset', () => {
  const rows = Array.from({length:8}, (_, id) => ({...booking,id}))
  const first = mergePage([], rows.slice(0,7), 0)
  assert.deepEqual(first.items, rows.slice(0,6))
  assert.equal(first.more, true)
  const last = mergePage(first.items, rows.slice(5), first.offset)
  assert.deepEqual(last, {items:rows, offset:9, more:false})
  assert.equal(mergePage([], rows.slice(0,6), 0).more, false)
  assert.deepEqual(mergePage([], [], 0).items, [])
})

test('cancel requires backend permission and an upcoming active event', () => {
  assert.equal(bookingActions(booking, now).cancel, true)
  assert.equal(bookingActions({...booking,can_cancel:false}, now).cancel, false)
  assert.equal(bookingActions(booking, Date.parse(booking.event.starts_at)).cancel, false)
  for (const display_status of ['started','event_cancelled','booking_cancelled']) {
    assert.equal(bookingActions({...booking,display_status}, now).cancel, false)
  }
})

test('only user cancellations on active upcoming events can be booked again', () => {
  const cancelled = {...booking,display_status:'booking_cancelled',can_cancel:false}
  assert.equal(bookingActions(booking, now).again, false)
  assert.equal(bookingActions(cancelled, now).again, true)
  assert.equal(bookingActions(cancelled, Date.parse(booking.event.starts_at)).again, false)
  const both = {...cancelled,event:{...booking.event,cancelled_at:'2030-02-01T00:00:00Z'}}
  assert.deepEqual(bookingActions(both, now), {cancel:false,again:false,view:false})
})

test('ticket prices come from the original booking total including free tickets', () => {
  assert.equal(unitPrice(booking),129900)
  assert.equal(unitPrice({...booking,total_price_paise:0}),0)
})

test('send a single full cancellation to the booking endpoint and never auto-retry errors', async () => {
  for (const status of [401,404,409,422,503,0]) {
    let calls = 0
    const request = async (path, options) => {
      calls++
      assert.equal(path,'bookings/one/cancel')
      assert.deepEqual(options,{token:'test',body:{}})
      throw Object.assign(new Error('failure'), {status})
    }
    await assert.rejects(cancelBooking(booking,'test',request), {status})
    assert.equal(calls,1)
  }
})
