import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/dm-sans'
import './style.css'
import { api, apiOrigin, eventDate, matchingEvents, money } from './catalog'
import Icon from './Icon'
import { Dialog, EventFlow } from './dialogs'

const prints = ['DEMO-BLOOM', 'DEMO-SCRIPT', 'DEMO-RUN', 'DEMO-CLAY']
const photos = [
  'ECHOES','STAGE','TECH','PRINT',
  'JAZZ','RALLY','LAUGH','LIGHT',
  'WEB','WALK','BASS','IMPROV',
].map(code => 'DEMO-' + code)
const quickDates = {today:'Today', tomorrow:'Tomorrow', weekend:'This Weekend'}
const categories = ['Music', 'Comedy', 'Sports', 'Theatre', 'Workshops', 'Tech']
const readFilters = () => Object.fromEntries(new URLSearchParams(location.search))

export function Artwork({ event, banner = false }) {
  const [failed, setFailed] = useState('')
  const poster = event.poster_url
  if (poster && failed !== poster) {
    return <img className="artwork" src={apiOrigin + poster} alt="" onError={() => setFailed(poster)} />
  }
  const index = prints.indexOf(event.event_code)
  if (index !== -1) return <div className={'artwork print print-' + index} />
  if (banner) return <div className="artwork echoes" />
  const photo = photos.indexOf(event.event_code)
  if (photo >= 0) return <div className="artwork photo" aria-hidden="true"
    style={{backgroundPosition: `${photo % 4 * 100 / 3}% ${Math.floor(photo / 4) * 50}%`}}>
    <strong>{event.name}</strong>
  </div>
  return <div className={'artwork fallback ' + event.category.toLowerCase().replace(/[^a-z]/g, '')}>
    <Icon name={event.category} size={58} />{event.category}
  </div>
}

function Info({ event }) {
  return <div className="event-meta">
    <Icon name="calendar" />{eventDate(event)}<span>·</span>
    <Icon name="pin" /><span className="truncate">{event.venue}</span>
  </div>
}

function Hero({ events, explore }) {
  const [slide, setSlide] = useState(0)
  const start = useRef(null)
  const featured = [...events].sort((a, b) => {
    const rank = item => item.event_code === 'DEMO-ECHOES' ? 2 : Number(Boolean(item.poster_url))
    return rank(b) - rank(a)
  }).slice(0, 3)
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
  const [events, setEvents] = useState(null)
  const [error, setError] = useState(false)
  const [revision, setRevision] = useState(0)
  const [filters, setFilters] = useState(readFilters)
  const [count, setCount] = useState(12)
  const [modal, setModal] = useState(null)
  const [token, setToken] = useState(() => sessionStorage.getItem('eventora'))
  const refresh = () => setRevision(value => value + 1)
  const close = () => setModal(null)
  function authenticate(value) {
    if (value) sessionStorage.setItem('eventora', value)
    else sessionStorage.removeItem('eventora')
    setToken(value)
  }
  useEffect(() => {
    const controller = new AbortController()
    setError(false)
    api('public/events', {signal: controller.signal}).then(setEvents).catch(() => {
      if (!controller.signal.aborted) setError(true)
    })
    return () => controller.abort()
  }, [revision])
  useEffect(() => {
    const restore = () => { setFilters(readFilters()); setCount(12); close() }
    window.addEventListener('popstate', restore)
    return () => window.removeEventListener('popstate', restore)
  }, [])
  function update(changes, reset = false) {
    const params = new URLSearchParams(reset ? {} : filters)
    for (const [key, value] of Object.entries(changes)) {
      if (value) params.set(key, value)
      else params.delete(key)
    }
    const target = params.size ? '?' + params : '/'
    if ('q' in changes && filters.q) history.replaceState(null, '', target)
    else history.pushState(null, '', target)
    setFilters(Object.fromEntries(params))
    setCount(12)
  }
  const visible = matchingEvents(events || [], filters)
  const activeFilters = ['from','to','min','max','open'].some(key => filters[key])
  const filtered = filters.q || filters.category || activeFilters || filters.when || filters.free
  const chips = ['All', ...categories]
  for (const {category} of events || []) {
    if (!chips.some(c => c.toLowerCase() === category.toLowerCase())) chips.push(category)
  }
  function browse(criteria) {
    update(criteria, true)
    window.scrollTo(0, 0)
  }
  const explore = event => setModal({page: 'details', event})
  const book = event => setModal({page: token ? 'book' : 'login', event})
  return <>
    <header><nav className="wrap">
      <a className="brand" href="/"><span>E</span>Eventora</a>
      <label className="search"><Icon name="search" size={23} />
        <input type="search" placeholder="Search events, venues..." aria-label="Search events, venues"
          value={filters.q || ''} onChange={e => update({q: e.target.value})} />
      </label>
      <div className="account">
        {token ? <>
          <button onClick={() => setModal({page:'history'})}>My bookings</button>
          <button onClick={() => authenticate(null)}>Sign out</button>
        </> : <button className="primary" onClick={() => setModal({page:'login'})}>Sign in</button>}
      </div>
    </nav></header>
    <main className="wrap">
      {!!events?.length && !filtered && <Hero events={events} explore={explore} />}
      <div className="chips">{chips.map(name => {
        const value = name === 'All' ? '' : name
        return <button key={name} aria-pressed={(filters.category || '') === value}
          onClick={() => update({category:value})}><Icon name={name} />{value || 'All events'}</button>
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
      {filtered && <button className="reset" onClick={() => update({}, true)}>Clear all filters <Icon name="close" size={16} /></button>}
      {error ? <div className="empty" role="alert">Couldn’t load events.<button className="primary" onClick={refresh}>Retry</button></div>
      : !events ? <div className="cards" aria-label="Loading events">{[1,2,3,4].map(key => <div key={key} className="poster animate-pulse" />)}</div>
      : !visible.length ? <p className="empty">{filtered ? 'No matching events. Try a different search or clear the filters.' : 'No upcoming events yet.'}</p>
      : <div className="cards">{visible.slice(0,count).map(event =>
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
      {!error && visible.length > 12 && <div className="pagination">
        <p role="status">Showing {Math.min(count, visible.length)} of {visible.length} events</p>
        {visible.length > count && <button className="control" onClick={() => setCount(count + 12)}>Load more</button>}
      </div>}
    </main>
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
          <button onClick={() => setModal({page:token ? 'history' : 'login'})}>
            {token ? 'My bookings' : 'Sign in'}
          </button>
          {token ? <button onClick={() => authenticate(null)}>Sign out</button>
            : <button onClick={() => setModal({page:'register'})}>Create account</button>}
        </div>
      </div>
      <div className="footer-base">© {new Date().getFullYear()} Eventora
        <button onClick={() => window.scrollTo(0, 0)}>Back to top ↑</button>
      </div>
    </div></footer>
    {modal?.page === 'filters' ? <Filters filters={filters} update={update} close={close} />
      : modal && <EventFlow initial={modal} token={token} authenticate={authenticate} refresh={refresh} close={close} />}
  </>
}

createRoot(document.getElementById('root')).render(<App />)
