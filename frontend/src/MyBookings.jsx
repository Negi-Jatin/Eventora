import { useEffect, useRef, useState } from 'react'
import { api, money } from './catalog'
import { eventTimes } from './details'
import { bookingActions, historyPath, mergePage, unitPrice, cancelBooking, cancellationMessage } from './bookings'
import { Artwork } from './Artwork'
import { Dialog } from './dialogs'
import Icon from './Icon'
import './bookings.css'

const tabs = {
  '':'All', confirmed:'Upcoming', started:'Past',
  booking_cancelled:'Cancelled by you', event_cancelled:'Event cancelled',
}
const labels = {...tabs, confirmed:'Confirmed', started:'Event started'}
const tickets = count => count + (count === 1 ? ' ticket' : ' tickets')
const stamp = value => new Date(value).toLocaleString('en-GB', {dateStyle:'medium', timeStyle:'short'})

function Badge({item}) {
  return <span className={'booking-badge ' + item.display_status}>{labels[item.display_status]}</span>
}

function Summary({item}) {
  const {event} = item
  const times = eventTimes(event)
  return <div className="ticket-summary">
    <div className="stub-photo"><Artwork event={event} /></div>
    <div>
      <h3>{event.name}</h3>
      <p><Icon name="calendar" size={17} />{times.date} · {times.time}</p>
      {times.local && <small>Your time · {times.local}</small>}
      <p><Icon name="pin" size={17} />{event.venue}</p>
    </div>
  </div>
}

function Details({item, close, cancel, explore, again}) {
  const [copied, setCopied] = useState('')
  const actions = bookingActions(item)
  async function copy() {
    try {
      await navigator.clipboard.writeText(item.id)
      setCopied('Copied')
    } catch {
      setCopied('Select the ID to copy it')
    }
  }
  return <Dialog title="Booking details" close={close} booking>
    <div className="ticket-dialog">
      <Summary item={item} />
      <Badge item={item} />
      <dl>
        <dt>Category</dt><dd>{item.event.category}</dd>
        <dt>Tickets</dt><dd>{item.ticket_count}</dd>
        <dt>Price per ticket</dt><dd>{money(unitPrice(item))}</dd>
        <dt>Total amount</dt><dd><strong>{money(item.total_price_paise)}</strong></dd>
        <dt>Booked on</dt><dd>{stamp(item.booked_at)}</dd>
        {item.cancelled_at && <><dt>Cancelled by you</dt><dd>{stamp(item.cancelled_at)}</dd></>}
        {item.event.cancelled_at && <><dt>Event cancelled</dt><dd>{stamp(item.event.cancelled_at)}</dd></>}
      </dl>
      <div className="booking-id">Booking ID <button onClick={copy}>{copied || 'Copy'}</button>
        <p>{item.id}</p></div>
      {actions.view && <button className="primary" onClick={() => explore(item.event)}>View event</button>}
      {actions.cancel && <button className="cancel-link" onClick={cancel}>Cancel booking</button>}
      {actions.again && again && <button className="primary mint" onClick={again}>Book again</button>}
    </div>
  </Dialog>
}

function Confirm({item, close, finish}) {
  const [busy, setBusy] = useState(false)
  const keep = useRef(null)
  const pending = useRef(false)
  useEffect(() => { keep.current.focus() }, [])
  function confirm() {
    if (pending.current) return
    pending.current = true
    setBusy(true)
    finish()
  }
  return <Dialog title="Cancel booking?" close={close} booking locked={busy}>
    <div className="ticket-dialog">
      <div className="cancel-summary">
        <Summary item={item} />
        <div><span>{tickets(item.ticket_count)}</span><strong>{money(item.total_price_paise)}</strong></div>
      </div>
      <p className="cancel-warning">{item.ticket_count === 1 ? 'Your ticket will be cancelled.' :
        'All ' + item.ticket_count + ' tickets will be cancelled.'} This action cannot be undone.</p>
      <button className="primary mint" ref={keep} disabled={busy} onClick={close}>Keep booking</button>
      <button className="cancel-confirm" disabled={busy} onClick={confirm}>
        {busy ? 'Cancelling…' : 'Cancel booking'}
      </button>
    </div>
  </Dialog>
}

function History({token, book, explore, back, expired, refreshCatalog}) {
  const [status, setStatus] = useState('')
  const [page, setPage] = useState({items:[]})
  const [request, setRequest] = useState({offset:0})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState(null)
  const [dialog, setDialog] = useState(null)
  const [available, setAvailable] = useState({})
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  function load(offset = 0) {
    setLoading(true)
    setError('')
    if (!offset) setPage({items:[]})
    setRequest({offset})
  }
  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    api(historyPath(status, request.offset), {token,signal}).then(rows => {
      if (signal.aborted) return
      setPage(old => mergePage(old.items, rows, request.offset))
    }).catch(err => {
      if (signal.aborted) return
      if (err.status === 401) expired()
      else setError('Couldn’t load bookings. Please try again.')
    }).finally(() => { if (!signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [token, status, request])

  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    const ids = new Set(page.items.filter(item => bookingActions(item).again).map(item => item.event.id))
    setAvailable({})
    for (const id of ids) {
      api('public/events/' + id, {signal}).then(event => {
        if (!signal.aborted && event.seats_available > 0) setAvailable(old => ({...old,[id]:event}))
      }).catch(() => {}) // Optional rebooking must not block history.
    }
    const starts = page.items.filter(item => !item.event.cancelled_at)
      .map(item => Date.parse(item.event.starts_at)).filter(t => t > Date.now())
    const timer = starts.length ? setTimeout(() => {
      setDialog(current => current && Date.parse(current.item.event.starts_at) <= Date.now() ? null : current)
      load()
    }, Math.min(2147483647, Math.max(0, Math.min(...starts) - Date.now()))) : null
    return () => { controller.abort(); clearTimeout(timer) }
  }, [page.items])

  function again(item) {
    const current = available[item.event.id]
    if (bookingActions(item).again && current) return () => {
      setDialog(null)
      book(current)
    }
  }

  async function finish(item) {
    try {
      const receipt = await cancelBooking(item, token)
      if (!mounted.current) return
      setNotice({message:tickets(receipt.ticket_count) + ' cancelled for ' + item.event.name + '.'})
    } catch (err) {
      if (!mounted.current) return
      if (err.status === 401) return expired()
      setNotice({message:cancellationMessage(err.status), warning:true})
    }
    setDialog(null)
    load()
    refreshCatalog()
    window.scrollTo(0, 0)
  }

  const selected = dialog?.item
  return <>
    <div className="history-tabs" aria-label="Filter bookings" role="group">
      {Object.entries(tabs).map(([key, label]) =>
        <button key={key} aria-pressed={status === key} onClick={() => {
          if (key !== status) { setNotice(null); setStatus(key); load() }
        }}>{label}</button>)}
    </div>
    {notice && <p className="booking-notice" role={notice.warning ? 'alert' : 'status'}>{notice.message}</p>}
    {page.items.map(item => <article className="ticket" key={item.id}>
      <div className="ticket-main">
        <Summary item={item} />
        <button className="ticket-view" onClick={() => setDialog({item,mode:'details'})}>
          View details <Icon name="arrow" size={18} />
        </button>
      </div>
      <div className="ticket-stub">
        <Badge item={item} />
        <p><strong>{money(item.total_price_paise)}</strong> · {tickets(item.ticket_count)}</p>
        {bookingActions(item).cancel && <button className="cancel-link"
          onClick={() => setDialog({item,mode:'cancel'})}>Cancel booking</button>}
        {again(item) && <button className="primary mint" onClick={again(item)}>Book again</button>}
      </div>
    </article>)}
    {loading && !page.items.length && <div aria-label="Loading bookings" className="animate-pulse">
      {[1,2,3].map(n => <div key={n} className="ticket-skeleton" />)}
    </div>}
    {error ? <div className="empty" role="alert">{error}
      <button className="primary" onClick={() => load(request.offset)}>Retry</button></div>
    : !loading && !page.items.length ? <div className="empty">
      <Icon name="All" size={48} />
      <h2>{status ? 'No bookings in this tab' : 'No bookings yet'}</h2>
      <button className="primary" onClick={back}>Explore events</button>
    </div> : page.more && <div className="pagination">
      <button className="control" disabled={loading} onClick={() => load(page.offset)}>
        {loading ? 'Loading…' : 'Load more'}
      </button>
    </div>}
    {dialog?.mode === 'details' && <Details item={selected} close={() => setDialog(null)}
      explore={explore} again={again(selected)} cancel={() => setDialog({item:selected, mode:'cancel'})} />}
    {dialog?.mode === 'cancel' && <Confirm item={selected} close={() => setDialog(null)}
      finish={() => finish(selected)} />}
  </>
}

export default function MyBookings({token, revision, back, signIn, ...props}) {
  useEffect(() => {
    document.title = 'My Bookings · Eventora'
    return () => { document.title = 'Eventora • Discover events' }
  }, [])
  return <main className="wrap my-bookings">
    <div className="detail-actions"><button onClick={back}><Icon name="arrow" />Back to events</button></div>
    <h1>My Bookings</h1>
    {token ? <History key={revision} token={token} back={back} {...props} />
      : <div className="empty">Sign in to see your bookings.
        <button className="primary" onClick={signIn}>Sign in</button></div>}
  </main>
}
