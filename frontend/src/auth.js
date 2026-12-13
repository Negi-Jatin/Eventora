export function credentials({email, password}) {
  return {email:email.trim(), password}
}

export function validateAuth(fields, register = false) {
  const {email, password} = credentials(fields)
  const errors = {}
  if (!email) errors.email = 'Enter your email address.'
  else if (email.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    errors.email = 'Enter a valid email address.'
  }
  if (!password) errors.password = 'Enter your password.'
  else if ([...password].length < 8 || [...password].length > 128) {
    errors.password = 'Use 8 to 128 characters.'
  }
  if (register && (!fields.confirm || fields.confirm !== password)) {
    errors.confirm = fields.confirm ? 'Passwords don’t match.' : 'Confirm your password.'
  }
  return errors
}

// Used only for the UI timer. The API still validates every protected request.
export function expiresAt(token) {
  try {
    const payload = token.split('.')[1].replaceAll('-', '+').replaceAll('_', '/')
    const {exp} = JSON.parse(atob(payload))
    return Number.isFinite(exp) ? exp * 1000 : 0
  } catch {
    return 0
  }
}

export function adminAccess(token, role, now = Date.now()) {
  return role === 'admin' && expiresAt(token) > now
}
