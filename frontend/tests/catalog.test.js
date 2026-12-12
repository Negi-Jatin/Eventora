import assert from 'node:assert/strict'
import test from 'node:test'
import { searchParams, money } from '../src/catalog.js'

test('combines discovery filters and requests a server page', () => {
  const params = searchParams({q:' Pune ', category:'Music', free:'1', open:'on', sort:'low'}, 12)
  assert.deepEqual(Object.fromEntries(params), {
    q:'Pune', category:'Music', max_price_paise:'0', available_only:'true',
    sort:'price_asc', limit:'12', offset:'12', include_meta:'true',
  })
})

test('empty searches are omitted and price bounds use paise', () => {
  const params = searchParams({q:' ', min:'0', max:'499.50', sort:'high'})
  assert.equal(params.has('q'), false)
  assert.equal(params.get('min_price_paise'), '0')
  assert.equal(params.get('max_price_paise'), '49950')
  assert.equal(params.get('sort'), 'price_desc')
})

test('quick dates use local midnight and stop at Monday', () => {
  const at = day => new Date(2026, 11, day)
  for (const [when, day, start, end] of [
    ['today',11,11,12], ['tomorrow',11,12,13], ['weekend',11,12,14],
    ['weekend',12,12,14], ['weekend',13,13,14],
  ]) {
    const params = searchParams({when}, 0, at(day))
    assert.equal(params.get('starts_from'), at(start).toISOString())
    assert.equal(params.get('starts_before'), at(end).toISOString())
  }
})

test('custom dates include the full final local day', () => {
  const params = searchParams({from:'2026-12-31', to:'2026-12-31'})
  assert.equal(params.get('starts_from'), new Date(2026,11,31).toISOString())
  assert.equal(params.get('starts_before'), new Date(2027,0,1).toISOString())
})

test('formats exact prices', () => {
  assert.equal(money(49950), '₹499.50')
  assert.equal(money(0), 'Free')
})
