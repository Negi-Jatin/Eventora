import { useEffect, useRef, useState } from 'react'
import { api, money, eventDate } from './catalog'
import { seats } from './details'
import { AuthForm } from './Account'
import Icon from './Icon'

export function Dialog({ title, close, children, booking, auth, locked }) {
  const ref = useRef(null)
  useEffect(() => {
    const dialog = ref.current
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog ref={ref} className={auth ? 'auth-dialog' : booking ? 'booking' : ''} aria-label={title}
    onCancel={e => locked ? e.preventDefault() : close()}>
    <div className="flex items-start justify-between gap-4">
      {!auth && <h2>{title}</h2>}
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
  const auth = page === 'login' || page === 'register'
  const [resume, setResume] = useState(initial.event ? 'book' : null)
  useEffect(() => {
    if (page === 'success' && !token) {
      close()
      return
    }
    if (!['book','history'].includes(page)) return
    if (!token) {
      setHistory([])
      setResume(page)
      navigate('login')
      setError('Your session expired. Please sign in again.')
      return
    }
    const controller = new AbortController()
    setReady(false)
    const path = page === 'history' ? 'bookings/me' : 'public/events/' + id
    api(path, {token, signal: controller.signal}).then(data => {
      if (controller.signal.aborted) return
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
        setHistory([])
        setResume(page)
        authenticate(null)
        navigate('login')
        setError('Your session expired. Please sign in again.')
        return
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

  async function submit(body) {
    if (busy) return
    let registered = false
    setBusy(true)
    setError('')
    try {
      if (page === 'book') {
        const result = await api('events/' + id + '/book', {token, body:{tickets:quantity, expected_price_paise:event.ticket_price_paise}})
        setReceipt(result)
        navigate('success')
        refresh()
      } else {
        if (page === 'register') {
          await api('auth/register', {body})
          registered = true
        }
        const result = await api('auth/login', {body})
        authenticate(result.access_token, body.email)
        if (resume) navigate(resume)
        else close()
      }
    } catch (err) {
      if (registered) {
        navigate('login')
        setError('Account created. Please sign in to continue.')
        return
      }
      if (page === 'book' && err.status === 401) {
        setResume('book')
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
      setError(err.status ? err.message : 'Couldn’t connect to Eventora. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  const total = page === 'book' && money(event.ticket_price_paise * quantity)
  return <Dialog title={titles[page]} auth={auth} booking={page === 'book'} locked={busy} close={close}>
    {auth ? <AuthForm register={page === 'register'} event={resume === 'book' ? event : null}
      busy={busy} navigate={navigate} submit={submit} error={error} clearError={() => setError('')} />
      : error && <p role="alert">{error}</p>}
    {page === 'book' && !ready && !error && <p role="status">Checking availability…</p>}
    {page === 'book' && !ready && error && <button className="primary mt-4"
      onClick={() => { setError(''); setReload(n => n + 1) }}>Retry</button>}
    {page === 'book' && ready && <form onSubmit={e => { e.preventDefault(); submit() }}>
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
