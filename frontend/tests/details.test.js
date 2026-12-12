import test from 'node:test'
import assert from 'node:assert/strict'
import { eventTimes, relatedEvents, seats } from '../src/details.js'

test('venue time and viewer time can fall on different dates', () => {
  const event = {starts_at:'2026-12-25T00:00:00Z', time_zone:'America/New_York'}
  const times = eventTimes(event, 'Asia/Kolkata')
  assert.match(times.date, /24 December 2026/)
  assert.match(times.time, /7:00/)
  assert.match(times.local, /25 Dec.*5:30/)
  assert.equal(eventTimes(event, event.time_zone).local, '')
})

test('suggestions omit the current event and show four at most', () => {
  const items = [1,2,3,4,5,6].map(id => ({id}))
  assert.deepEqual(relatedEvents(items, 2).map(item => item.id), [1,3,4,5])
})

test('availability always shows an exact count', () => {
  assert.equal(seats(0), '0 seats available')
  assert.equal(seats(1), 'Only 1 seat left')
  assert.equal(seats(5), 'Only 5 seats left')
  assert.equal(seats(60), '60 seats available')
})
