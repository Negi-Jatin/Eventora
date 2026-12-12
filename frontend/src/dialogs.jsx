import { useEffect, useRef, useState } from 'react'
import { api, money, eventDate } from './catalog'
import { seats } from './details'
import Icon from './Icon'

export function Dialog({ title, close, children, booking, locked }) {
  const ref = useRef(null)
  useEffect(() => {
    const dialog = ref.current
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog ref={ref} className={booking ? 'booking' : ''} aria-label={title}
    onCancel={e => locked ? e.preventDefault() : close()}>
    <div className="flex items-start justify-between gap-4">
      <h2>{title}</h2>
      <button disabled={locked} onClick={close} aria-label="Close"><Icon name="close" size={24} /></button>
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
  const [reload, setReload] = useState(0)
  const [notice, setNotice] = useState('')
  const id = event?.id
  useEffect(() => {
    if (!['book','history'].includes(page)) return
    const controller = new AbortController()
    setReady(false)
    const path = page === 'history' ? 'bookings/me' : 'public/events/' + id
    api(path, {token, signal: controller.signal}).then(data => {
      if (page === 'history') setHistory(data)
      else {
        if (data.ticket_price_paise !== event.ticket_price_paise) {
          setNotice('Price changed. Review the new total before confirming.')
        }
        setEvent(data)
        setQuantity(n => Math.min(n, data.seats_available))
      }
      setReady(true)
    }).catch(err => {
      if (controller.signal.aborted) return
      if (err.status === 401) {
        authenticate(null)
        setPage('login')
      }
      setError(err.status === 404 ? 'This event is no longer available.' : err.message)
    })
    return () => controller.abort()
  }, [page, id, token, reload])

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
        const result = await api('events/' + id + '/book', {token, body:{tickets:quantity, expected_price_paise:event.ticket_price_paise}})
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
      if (page === 'book' && [409,404].includes(err.status)) {
        setReady(false)
        setReload(n => n + 1)
        refresh()
        setNotice(err.message)
        return
      }
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const total = page === 'book' && money(event.ticket_price_paise * quantity)
  return <Dialog title={titles[page]} booking={page === 'book'} locked={busy} close={close}>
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
    {page === 'book' && !ready && !error && <p role="status">Checking availability…</p>}
    {page === 'book' && !ready && error && <button className="primary mt-4"
      onClick={() => { setError(''); setReload(n => n + 1) }}>Retry</button>}
    {page === 'book' && ready && <form onSubmit={submit}>
      <div className="booking-info">
        <h3>{event.name}</h3>
        <p><Icon name="calendar" />{eventDate(event, true)}</p>
        <p><Icon name="pin" />{event.venue}</p>
        <strong>{seats(event.seats_available)}</strong>
      </div>
      {notice && <p role="status">{notice}</p>}
      <div className="ticket-stepper">
        <strong>Tickets</strong>
        <button type="button" disabled={busy || quantity <= 1} aria-label="Remove ticket"
          onClick={() => setQuantity(quantity - 1)}>−</button>
        <output aria-label="Tickets">{quantity}</output>
        <button type="button" disabled={busy || quantity >= event.seats_available} aria-label="Add ticket"
          onClick={() => setQuantity(quantity + 1)}>+</button>
      </div>
      <div className="booking-price">
        <span>{money(event.ticket_price_paise)} × {quantity}</span><span>{total}</span>
      </div>
      <div className="booking-total"><strong>Total</strong><strong aria-live="polite">{total}</strong></div>
      <button className="primary mint" disabled={busy || !quantity}>
        {busy ? 'Booking…' : quantity ? 'Confirm booking' : 'Sold out'}
      </button>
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
