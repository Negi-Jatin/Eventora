import { useEffect, useRef, useState } from 'react'
import { api, money, eventDate } from './catalog'
import Icon from './Icon'

export function Dialog({ title, close, children }) {
  const ref = useRef(null)
  useEffect(() => {
    const dialog = ref.current
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog ref={ref} aria-label={title} onCancel={close}>
    <div className="flex items-start justify-between gap-4">
      <h2>{title}</h2>
      <button onClick={close} aria-label="Close"><Icon name="close" size={24} /></button>
    </div>
    {children}
  </dialog>
}

const titles = {
  login: 'Sign in', register: 'Create account', book: 'Book tickets',
  success: 'Booking confirmed', history: 'My bookings',
}

export function EventFlow({ initial, token, authenticate, close, refresh }) {
  const [page, setPage] = useState(initial.page)
  const [event, setEvent] = useState(initial.event)
  const [quantity, setQuantity] = useState(1)
  const [receipt, setReceipt] = useState(null)
  const [history, setHistory] = useState([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [ready, setReady] = useState(false)
  const id = event?.id
  useEffect(() => {
    if (!['book','details','history'].includes(page)) return
    const controller = new AbortController()
    setReady(false)
    const path = page === 'history' ? 'bookings/me' : 'public/events/' + id
    api(path, {token, signal: controller.signal}).then(data => {
      if (page === 'history') setHistory(data)
      else setEvent(data)
      setReady(true)
    }).catch(err => {
      if (controller.signal.aborted) return
      if (err.status === 401) {
        authenticate(null)
        setPage('login')
      }
      setError(err.message)
    })
    return () => controller.abort()
  }, [page, id, token])

  function navigate(next) {
    setReady(false)
    setError('')
    setPage(next)
  }

  async function submit(e) {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try {
      if (page === 'book') {
        const result = await api('events/' + id + '/book', {token, body:{tickets:Number(quantity)}})
        setReceipt(result)
        navigate('success')
        refresh()
      } else {
        const body = Object.fromEntries(new FormData(e.currentTarget))
        if (page === 'register') await api('auth/register', {body})
        const result = await api('auth/login', {body})
        authenticate(result.access_token)
        if (id) navigate('book')
        else close()
      }
    } catch (err) {
      if (page === 'book' && err.status === 401) {
        authenticate(null)
        navigate('login')
      }
      if (page === 'book' && err.status === 409) {
        setReady(false)
        refresh()
      }
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return <Dialog title={titles[page] || event.name} close={close}>
    {error && <p role="alert">{error}</p>}
    {['login','register'].includes(page) && <form onSubmit={submit}>
      {event && <p>Continue to {event.name}</p>}
      <label>Email<input name="email" type="email" autoComplete="email" required /></label>
      <label>Password<input name="password" type="password" minLength={8} maxLength={128}
        autoComplete={page === 'register' ? 'new-password' : 'current-password'} required /></label>
      <button disabled={busy} className="primary">{busy ? 'Please wait…' : titles[page]}</button>
      <button type="button" disabled={busy} onClick={() => navigate(page === 'login' ? 'register' : 'login')}>
        {page === 'login' ? 'New to Eventora? Create account' : 'Already registered? Sign in'}
      </button>
    </form>}
    {['details','book'].includes(page) && <form onSubmit={submit}>
      {page === 'book' && <h3>{event.name}</h3>}
      <p>{eventDate(event, true)}<br />{event.venue}</p>
      {page === 'details' && <p className="whitespace-pre-line">{event.description}</p>}
      <p>{money(event.ticket_price_paise)} · {event.seats_available} seats available</p>
      {page === 'details' ?
        <button type="button" className="primary" disabled={!ready || !event.seats_available}
          onClick={() => navigate(token ? 'book' : 'login')}>{event.seats_available ? 'Book tickets' : 'Sold out'}</button>
        : <>
          <label>Tickets<input type="number" min="1" max={event.seats_available} value={quantity}
            onChange={e => setQuantity(e.target.value)} required /></label>
          <button className="primary" disabled={busy || !ready || !event.seats_available}>
            {busy ? 'Booking…' : 'Confirm booking · ' + money(event.ticket_price_paise * quantity)}
          </button>
        </>}
    </form>}
    {page === 'success' && <div className="grid gap-3 mt-5">
      <h3>{event.name}</h3><p>{receipt.ticket_count} tickets · {money(receipt.total_price_paise)}</p>
      <p className="text-sm">Booking ID {receipt.id}</p>
      <button className="primary" onClick={() => navigate('history')}>My bookings</button>
    </div>}
    {page === 'history' && ready && <div className="mt-4">
      {!history.length && <p>No bookings yet.</p>}
      {history.map(item => <div className="py-3 border-t border-gray-200" key={item.id}>
        <h3>{item.event.name}</h3><p>{eventDate(item.event, true)}</p>
        <p>{item.ticket_count} tickets · {money(item.total_price_paise)} · {item.display_status.replaceAll('_',' ')}</p>
      </div>)}
    </div>}
  </Dialog>
}
