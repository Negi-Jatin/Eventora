import { useEffect, useRef, useState } from 'react'
import Icon from './Icon'
import { validateAuth, credentials } from './auth'
import './account.css'

export function Account({email, bookings, signOut, admin}) {
  const [open, setOpen] = useState(false)
  const root = useRef(null)
  const trigger = useRef(null)
  useEffect(() => {
    if (!open) return
    const outside = e => { if (!root.current.contains(e.target)) setOpen(false) }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])
  const avatar = <span className="avatar">{email?.[0]?.toUpperCase() || 'E'}</span>
  return <div className="profile" ref={root}
    onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false) }}
    onKeyDown={e => {
      if (e.key === 'Escape') { setOpen(false); trigger.current.focus() }
    }}>
    <button className="account-trigger" ref={trigger} onClick={() => setOpen(!open)}
      aria-label="Account menu" aria-expanded={open}>{avatar}<Icon name="down" size={17} /></button>
    {open && <div className="profile-panel">
      <div>{avatar}<strong>{email || 'My account'}</strong></div>
      {admin && <a href="/admin"><Icon name="calendar" />Admin dashboard</a>}
      <button onClick={() => { setOpen(false); trigger.current.focus(); bookings() }}>
        <Icon name="All" />My bookings
      </button>
      <button onClick={signOut}><Icon name="logout" />Sign out</button>
    </div>}
  </div>
}

function PasswordField({confirm = false, register, error, busy}) {
  const [visible, setVisible] = useState(false)
  const name = confirm ? 'confirm' : 'password'
  const label = confirm ? 'Confirm password' : 'Password'
  const hint = register && !confirm && !error
  return <div>
    <label htmlFor={name}>{label}</label>
    <div className="password-field">
      <input id={name} name={name} type={visible ? 'text' : 'password'} required
        autoComplete={register ? 'new-password' : 'current-password'} disabled={busy}
        aria-invalid={!!error} aria-describedby={error || hint ? name + '-note' : undefined} />
      <button type="button" onClick={() => setVisible(!visible)}
        aria-label={(visible ? 'Hide ' : 'Show ') + label.toLowerCase()}>
        <Icon name={visible ? 'hidden' : 'eye'} />
      </button>
    </div>
    {hint && <small id="password-note">At least 8 characters</small>}
    {error && <small id={name + '-note'} role="alert">{error}</small>}
  </div>
}

export function AuthForm({register, event, busy, navigate, submit, error, clearError}) {
  const [errors, setErrors] = useState({})
  function validate(e) {
    e.preventDefault()
    const values = Object.fromEntries(new FormData(e.currentTarget))
    const problems = validateAuth(values, register)
    setErrors(problems)
    const first = Object.keys(problems)[0]
    if (first) e.currentTarget.elements[first].focus()
    else submit(credentials(values))
  }
  return <>
    <div className="brand"><span>E</span>Eventora</div>
    <h2>{register ? 'Create your account' : 'Welcome back'}</h2>
    {event && <p className="continue">{register ? 'Sign up' : 'Sign in'} to continue to {event.name}</p>}
    <form noValidate onSubmit={validate} onInput={e => {
      clearError()
      const name = e.target.name
      setErrors(prev => ({...prev, [name]:null, ...(name === 'password' && {confirm:null})}))
    }}>
      {error && <p role="alert">{error}</p>}
      <div>
        <label htmlFor="email">Email address</label>
        <input type="email" name="email" id="email" autoComplete="email" placeholder="you@example.com"
          autoFocus required disabled={busy} aria-invalid={!!errors.email}
          aria-describedby={errors.email ? 'email-note' : undefined} />
        {errors.email && <small id="email-note" role="alert">{errors.email}</small>}
      </div>
      <PasswordField key={String(register)} register={register} busy={busy} error={errors.password} />
      {register && <PasswordField confirm register busy={busy} error={errors.confirm} />}
      <button disabled={busy} className="primary mint">{busy ? 'Please wait…' : register ? 'Create account' : 'Sign in'}</button>
      <p>{register ? 'Already registered?' : 'Don’t have an account?'}{' '}
        <button type="button" disabled={busy} onClick={() => {
          setErrors({})
          navigate(register ? 'login' : 'register')
        }}>{register ? 'Sign in' : 'Sign up'}</button>
      </p>
    </form>
  </>
}
