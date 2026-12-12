import assert from 'node:assert/strict'
import test from 'node:test'
import { matchingEvents, money } from '../src/catalog.js'

const show = {
  name: 'Echoes Live', category: 'Music', venue: 'Pune', starts_at: '2030-01-01T20:30:00Z',
  time_zone: 'Asia/Kolkata', ticket_price_paise: 49950, seats_available: 2,
}
const free = { ...show, name: 'Meetup', ticket_price_paise: 0, seats_available: 0 }
const events = [show, free]

test('combines case-insensitive discovery with inclusive prices and availability', () => {
  assert.deepEqual(matchingEvents(events, {q:'PUNE', category:'music', open:'on', max:'499.50'}), [show])
  assert.deepEqual(matchingEvents(events, {q:'echo', min:'500'}), [])
  assert.deepEqual(matchingEvents(events, {max:'0'}), [free])
})

test('uses the local calendar day at the venue', () => {
  assert.deepEqual(matchingEvents(events, {to:'2030-01-01'}), [])
  assert.deepEqual(matchingEvents(events, {from:'2030-01-02', to:'2030-01-02'}), events)
})

test('sorting preserves the original start order and formats exact prices', () => {
  assert.deepEqual(matchingEvents(events, {sort:'low'}), [free, show])
  assert.deepEqual(events, [show, free])
  assert.equal(money(49950), '₹499.50')
  assert.equal(money(0), 'Free')
})
