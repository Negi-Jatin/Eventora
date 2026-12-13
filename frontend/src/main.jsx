import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/dm-sans'
import './style.css'
import { api, eventDate, money, pageSize, searchParams } from './catalog'
import { Artwork } from './Artwork'
import MyBookings from './MyBookings'
import EventDetails from './EventDetails'
import { Account } from './Account'
import { expiresAt, adminAccess } from './auth'
import Admin from './Admin.jsx'
import Icon from './Icon'
import { Dialog, EventFlow } from './dialogs'

const quickDates = {today:'Today', tomorrow:'Tomorrow', weekend:'This Weekend'}
const readFilters = () => Object.fromEntries(new URLSearchParams(location.search))

const bookingsRoute = () => /^\/my-bookings\/?$/.test(location.pathname)
const adminRoute = /^\/admin(?:\/new|\/edit\/[^/]+)?\/?$/.test(location.pathname)
const eventRoute = () => location.pathname.match(/^\/events\/([^/]+)\/?$/)?.[1] || ''

function Info({ event }) {
  return <div className="event-meta">
    <Icon name="calendar" />{eventDate(event)}<span>·</span>
    <Icon name="pin" /><span className="truncate">{event.venue}</span>
  </div>
}

function Hero({ events, explore }) {
  const [slide, setSlide] = useState(0)
  const start = useRef(null)
  const featured = [...events].sort((a, b) =>
    Number(Boolean(b.poster_url)) - Number(Boolean(a.poster_url))
  ).slice(0, 3)
  const current = slide % featured.length
  const event = featured[current]
  const move = delta => setSlide((current + delta + featured.length) % featured.length)
  return <section className="hero" aria-label="Featured events"
    onTouchStart={e => start.current = e.touches[0].clientX}
    onTouchEnd={e => {
      const distance = start.current - e.changedTouches[0].clientX
      if (Math.abs(distance) > 55) move(Math.sign(distance))
    }}>
    <Artwork event={event} banner />
    <div className="hero-text" aria-live="polite">
      <p>Find your next unforgettable experience.</p>
      <h1>{event.name}</h1>
      <Info event={event} />
      <button className="primary mint" onClick={() => explore(event)}>Explore event <Icon name="next" /></button>
    </div>
    {featured.length > 1 && <>
      <div className="dots">{featured.map((item, i) =>
        <button key={item.id} aria-label={'Show ' + item.name} aria-pressed={current === i}
          onClick={() => setSlide(i)} />)}</div>
      <div className="arrows">
        <button aria-label="Previous event" onClick={() => move(-1)}><Icon name="arrow" /></button>
        <button aria-label="Next event" onClick={() => move(1)}><Icon name="arrow" /></button>
      </div>
    </>}
  </section>
}

function Filters({ filters, update, close }) {
  const [error, setError] = useState('')
  function submit(e) {
    e.preventDefault()
    const values = Object.fromEntries(new FormData(e.currentTarget))
    if (values.from && values.to && values.from > values.to) return setError('Choose an end date on or after the start date.')
    if (values.max && Number(values.min) > Number(values.max)) return setError('Maximum price must be at least the minimum.')
    if (values.from || values.to) values.when = ''
    if (Number(values.min) > 0) values.free = ''
    update({ ...values, open: values.open || '' })
    close()
  }
  return <Dialog close={close} title="Filters">
    <form onSubmit={submit}>
      <div className="grid grid-cols-2 gap-3">
        <label>From<input type="date" name="from" defaultValue={filters.from} /></label>
        <label>To<input type="date" name="to" defaultValue={filters.to} /></label>
        <label>Min price (₹)<input type="number" min="0" step=".01" name="min" defaultValue={filters.min} /></label>
        <label>Max price (₹)<input type="number" min="0" step=".01" name="max" defaultValue={filters.max} /></label>
      </div>
      <label className="flex items-center gap-2"><input type="checkbox" name="open" defaultChecked={!!filters.open} /> Available tickets only</label>
      {error && <p role="alert">{error}</p>}
      <div className="flex justify-between">
        <button type="button" onClick={() => { update({from:'', to:'', min:'', max:'', open:''}); close() }}>Reset</button>
        <button className="primary">Apply filters</button>
      </div>
    </form>
  </Dialog>
}

function App() {
  const [myBookings, setMyBookings] = useState(bookingsRoute)
  const [eventId, setEventId] = useState(eventRoute)
  const [revision, setRevision] = useState(0)
  const [page, setPage] = useState({items:[], categories:[]})
  const [request, setRequest] = useState(() => ({filters:readFilters(), offset:0}))
  const {filters, offset} = request
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [modal, setModal] = useState(null)
  const [token, setToken] = useState(() => sessionStorage.getItem('eventora'))
  const role = sessionStorage.getItem('eventora-role')
  const admin = adminAccess(token, role)
  function load(filters, offset = 0, delay = 0) {
    setError('')
    setLoading(true)
    setRequest({filters, offset, delay})
  }
  function refresh() {
    setRevision(n => n + 1)
    load(filters)
  }
  const close = () => setModal(null)
  function showBookings() {
    if (adminRoute) return location.assign('/my-bookings')
    close()
    if (!myBookings) history.pushState(null, '', '/my-bookings')
    setEventId('')
    setMyBookings(true)
    setRevision(n => n + 1)
  }
  function signOut() {
    authenticate(null)
    if (myBookings) browse({})
  }
  useEffect(() => {
    if ((myBookings || adminRoute) && !token) setModal({page:'login'})
  }, [myBookings, token])
  function authenticate(value, email, accountRole) {
    if (value) {
      sessionStorage.setItem('eventora', value)
      sessionStorage.setItem('eventora-email', email.toLowerCase())
      if (accountRole) sessionStorage.setItem('eventora-role', accountRole)
      else sessionStorage.removeItem('eventora-role')
    } else {
      sessionStorage.removeItem('eventora')
      sessionStorage.removeItem('eventora-email')
      sessionStorage.removeItem('eventora-role')
    }
    setToken(value)
  }
  useEffect(() => {
    if (!token) return
    const remaining = expiresAt(token) - Date.now()
    const timer = setTimeout(() => authenticate(null), Math.max(0, remaining))
    return () => clearTimeout(timer)
  }, [token])
  useEffect(() => {
    if (adminRoute) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const params = searchParams(filters, offset)
        const result = await api('public/events/search?' + params, {signal:controller.signal})
        if (controller.signal.aborted) return
        setPage(previous => {
          if (!offset) return result
          const events = new Map(previous.items.map(event => [event.id, event]))
          for (const event of result.items) events.set(event.id, event)
          return {...result, items:[...events.values()]}
        })
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(err.status === 422 || err instanceof RangeError
            ? 'Check your search and filter values.' : 'Couldn’t load events.')
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }, request.delay || 0)
    return () => { clearTimeout(timer); controller.abort() }
  }, [request])
  useEffect(() => {
    history.scrollRestoration = 'manual'
    const restore = () => {
      close()
      const id = eventRoute()
      setMyBookings(bookingsRoute())
      setEventId(id)
      if (!id && !bookingsRoute() && new URLSearchParams(filters).toString() !== location.search.slice(1)) load(readFilters())
    }
    window.addEventListener('popstate', restore)
    return () => window.removeEventListener('popstate', restore)
  }, [filters])
  useLayoutEffect(() => {
    window.scrollTo(0, eventId || myBookings ? 0 : history.state?.scroll || 0)
  }, [eventId, myBookings, filters])
  function update(changes, reset = false) {
    const params = new URLSearchParams(reset || eventId || myBookings ? {} : filters)
    for (const [key, value] of Object.entries(changes)) {
      if (value) params.set(key, value)
      else params.delete(key)
    }
    const target = params.size ? '/?' + params : '/'
    if (!myBookings && !eventId && 'q' in changes && filters.q) history.replaceState(null, '', target)
    else history.pushState(null, '', target)
    setMyBookings(false)
    setEventId('')
    load(Object.fromEntries(params), 0, changes.q ? 350 : 0)
  }
  const {items:events, categories} = page
  const activeFilters = ['from','to','min','max','open'].some(key => filters[key])
  const filtered = filters.q?.trim() || filters.category || activeFilters || filters.when || filters.free
  function browse(criteria) {
    update(criteria, true)
    window.scrollTo(0, 0)
  }
  function explore(event) {
    if (!eventId) history.replaceState({scroll:window.scrollY}, '')
    const depth = eventId ? (history.state?.depth || 0) : 0
    history.pushState({depth:eventId && !depth ? 0 : depth + 1}, '', '/events/' + event.id)
    setMyBookings(false)
    setEventId(event.id)
  }
  function back() {
    if (history.state?.depth) history.go(-history.state.depth)
    else browse({})
  }
  const book = event => setModal({page: token ? 'book' : 'login', event})
  const account = token ? <Account email={sessionStorage.getItem('eventora-email')}
    admin={admin} bookings={showBookings} signOut={signOut} />
    : <button className="primary" onClick={() => setModal({page:'login'})}>Sign in</button>
  if (adminRoute) return <>
    <header><nav className="wrap admin-nav">
      <a className="brand" href="/admin"><span>E</span>Eventora</a><strong>Admin</strong>
      <a href="/" className="ml-auto text-sm font-semibold">View website ↗</a>
      <div className="account">{account}</div>
    </nav></header>
    {!token ? <main className="empty">Sign in to access the admin dashboard.</main>
      : !role ? <main className="empty">Sign in again to check your account role.
        <button className="primary" onClick={signOut}>Sign in again</button></main>
      : !admin ? <main className="empty"><h2 className="mx-auto">Access denied</h2>
        <p>Only admins can access this dashboard.</p><a className="primary" href="/">Back to events</a></main>
      : <Admin Filters={Filters} token={token} onExpired={signOut} />}
    {modal && <EventFlow initial={modal} token={token} authenticate={authenticate} close={close} />}
  </>
  return <>
    <header><nav className="wrap">
      <a className="brand" href="/"><span>E</span>Eventora</a>
      <label className="search"><Icon name="search" size={23} />
        <input type="search" maxLength={200} placeholder="Search events, venues, categories..." aria-label="Search events, venues"
          value={eventId || myBookings ? '' : filters.q || ''} onChange={e => update({q: e.target.value})} />
      </label>
      <div className="account">{account}</div>
    </nav></header>
    {myBookings ? <MyBookings token={token} revision={revision} book={book} explore={explore}
      back={() => browse({})} signIn={() => setModal({page:'login'})}
      expired={() => authenticate(null)} refreshCatalog={() => load(filters)} />
    : eventId ? <EventDetails key={eventId} id={eventId} explore={explore} book={book} back={back} revision={revision} />
    : <main className="wrap">
      {!!events.length && !filtered && (offset > 0 || (!loading && !error)) && <Hero events={events.slice(0, pageSize)} explore={explore} />}
      <div className="chips">{['', ...categories].map(value => {
        return <button key={value} aria-pressed={(filters.category || '') === value}
          onClick={() => update({category:value})}><Icon name={value || 'All'} />{value || 'All events'}</button>
      })}</div>
      <div className="quick" role="group" aria-label="Quick filters">
        {Object.entries(quickDates).map(([key, label]) =>
          <button key={key} aria-pressed={filters.when === key}
            onClick={() => update({when:filters.when === key ? '' : key, from:'', to:''})}>{label}</button>)}
        <button aria-pressed={!!filters.free}
          onClick={() => update({free:filters.free ? '' : '1', min:''})}>Free Events</button>
      </div>
      <div className="toolbar">
        <h2>{filtered ? 'Search results' : 'Upcoming events'}</h2>
        <button className="control" aria-label="Filters" aria-pressed={activeFilters} onClick={() => setModal({page:'filters'})}>
          <Icon name="filter" /><span>Filters</span>
        </button>
        <label className="control sort">
          <span>Sort by: {({low:'Price ↑',high:'Price ↓'})[filters.sort] || 'Earliest'}</span><Icon name="down" />
          <select aria-label="Sort by" value={filters.sort || ''} onChange={e => update({sort:e.target.value})}>
            <option value="">Earliest first</option><option value="low">Price low to high</option><option value="high">Price high to low</option>
          </select>
        </label>
      </div>
      {filtered && <button className="reset" onClick={() => update({sort:filters.sort}, true)}>Clear all filters <Icon name="close" size={16} /></button>}
      {error && !offset ? <div className="empty" role="alert">{error}<button className="primary" onClick={refresh}>Retry</button></div>
      : loading && !offset ? <div className="cards" aria-label="Loading events">{[1,2,3,4].map(key => <div key={key} className="poster animate-pulse" />)}</div>
      : !events.length ? <p className="empty">{filtered ? 'No matching events. Try a different search or clear the filters.' : 'No upcoming events yet.'}</p>
      : <div className="cards">{events.map(event =>
        <article key={event.id}>
          <button className="card-link" onClick={() => explore(event)}>
            <div className="poster"><Artwork event={event} /></div>
            <h3>{event.name}</h3><Info event={event} />
          </button>
          <div className="price"><strong>{money(event.ticket_price_paise)}</strong>
            {event.seats_available > 0 && event.seats_available <= 10 && <small>{event.seats_available} left</small>}
            <button className="primary" disabled={!event.seats_available} onClick={() => book(event)}>
              {event.seats_available ? 'Book' : 'Sold out'}
            </button>
          </div>
        </article>
      )}</div>}
      {(offset > 0 || (!loading && !error)) && (page.total > pageSize || offset > 0) && <div className="pagination">
        <p role="status">Showing {events.length} of {page.total} events</p>
        {error && <span role="alert">{error}</span>}
        {page.has_more && <button className="control" disabled={loading}
          onClick={() => load(filters, page.offset + page.limit)}>
          {loading ? 'Loading…' : error ? 'Retry' : 'Load more'}
        </button>}
      </div>}
    </main>}
    <footer><div className="wrap">
      <div className="footer-links">
        <div><a className="brand" href="/"><span>E</span>Eventora</a>
          <p>Find your next live experience.</p></div>
        <div><strong>Discover</strong>
          <button onClick={() => browse({})}>All events</button>
          <button onClick={() => browse({when:'weekend'})}>This weekend</button>
          <button onClick={() => browse({free:'1'})}>Free events</button>
        </div>
        <div><strong>Categories</strong>
          <div className="footer-categories">{categories.map(category =>
            <button key={category} onClick={() => browse({category})}>{category}</button>)}</div>
        </div>
        <div><strong>Account</strong>
          <button onClick={token ? showBookings : () => setModal({page:'login'})}>
            {token ? 'My bookings' : 'Sign in'}
          </button>
          {token ? <button onClick={signOut}>Sign out</button>
            : <button onClick={() => setModal({page:'register'})}>Create account</button>}
        </div>
      </div>
      <div className="footer-base">© {new Date().getFullYear()} Eventora
        <button onClick={() => window.scrollTo(0, 0)}>Back to top ↑</button>
      </div>
    </div></footer>
    {modal?.page === 'filters' ? <Filters filters={filters} update={update} close={close} />
      : modal && <EventFlow showBookings={showBookings} initial={modal} token={token} authenticate={authenticate} refresh={refresh} close={close} />}
  </>
}

createRoot(document.getElementById('root')).render(<App />)
