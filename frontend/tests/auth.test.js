import test from 'node:test'
import assert from 'node:assert/strict'
import { validateAuth, credentials, expiresAt } from '../src/auth.js'

const fields = {email:' User@Example.com ', password:' abc123 ', confirm:' abc123 '}

test('only credentials go to the API, preserving password spaces', () => {
  assert.deepEqual(credentials(fields), {email:'User@Example.com', password:' abc123 '})
  assert.deepEqual(validateAuth(fields, true), {})
})

test('only registration needs matching passwords', () => {
  const bad = {...fields, confirm:'abc123'}
  assert.ok(validateAuth(bad, true).confirm)
  assert.deepEqual(validateAuth(bad, false), {})
})

test('rejects missing fields, invalid email and passwords outside API limits', () => {
  for (const email of ['', 'a@', 'bad email', 'a@b', 'x'.repeat(250) + '@test.com']) {
    assert.ok(validateAuth({...fields, email}).email)
  }
  for (const length of [0, 7, 129]) {
    assert.ok(validateAuth({...fields, password:'a'.repeat(length)}).password)
  }
  assert.deepEqual(validateAuth({...fields, password:'a'.repeat(128)}), {})
})

test('expiry uses milliseconds and malformed values expire immediately', () => {
  assert.equal(expiresAt('bad'), 0)
  assert.equal(expiresAt('a.' + btoa('{"exp":1234}') + '.b'), 1234000)
})
