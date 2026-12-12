import { useEffect, useState } from 'react'
import { api, money } from './catalog'
import { eventTimes, relatedEvents, seats } from './details'
import { Artwork } from './Artwork'
import Icon from './Icon'
import './details.css'

function Share({event}) {
  const [status, setStatus] = useState('')
  const url = location.origin + '/events/' + event.id
  async function share() {
    if (navigator.share) {
      try {
        await navigator.share({title:event.name, url})
        return
      } catch (err) {
        if (err.name === 'AbortError') return
      }
    }
    try {
      await navigator.clipboard.writeText(url)
      setStatus('Link copied')
    } catch {
      setStatus('manual')
    }
  }
  return <div className="share-event">
    <button onClick={share}><Icon name="share" /><span role="status">{status === 'Link copied' ? status : 'Share'}</span></button>
    {status === 'manual' && <input aria-label="Copy event link" readOnly value={url}
      autoFocus onFocus={e => e.target.select()} />}
  </div>
}

export default function EventDetails({id, explore, book, back, revision}) {
  const [event, setEvent] = useState(null)
  const [related, setRelated] = useState([])
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    setError('')
    api('public/events/' + encodeURIComponent(id), {signal}).then(data => {
      if (signal.aborted) return
      setEvent(data)
      const params = new URLSearchParams({category:data.category, limit:5, available_only:true})
      api('public/events/search?' + params, {signal}).then(items => {
        if (!signal.aborted) setRelated(relatedEvents(items, data.id))
      }).catch(() => { if (!signal.aborted) setRelated([]) })
    }).catch(err => {
      if (signal.aborted) return
      setEvent(null)
      setError([404,422].includes(err.status) ? 'unavailable' : 'offline')
    })
    return () => controller.abort()
  }, [id, retry, revision])

  useEffect(() => {
    if (!event) return
    document.title = event.name + ' · Eventora'
    let timer
    function checkStart() {
      const remaining = Date.parse(event.starts_at) - Date.now()
      if (remaining <= 0) setError('unavailable')
      else timer = setTimeout(checkStart, Math.min(remaining, 2147483647))
    }
    checkStart()
    return () => {
      clearTimeout(timer)
      document.title = 'Eventora • Discover events'
    }
  }, [event])

  const times = event && eventTimes(event)
  return <main className="wrap detail">
    <div className="detail-actions">
      <button onClick={back}><Icon name="arrow" />Back to events</button>
      {event && !error && <Share event={event} />}
    </div>
    {error ? <div className="empty" role="alert">
      {error === 'offline' ? <>
        Couldn’t load this event.
        <button className="primary" onClick={() => setRetry(retry + 1)}>Retry</button>
      </> : <>
        <h2>This event is no longer available.</h2>
        <p>It may have started, ended or been cancelled.</p>
        <button className="primary" onClick={back}>Explore other events</button>
      </>}
    </div> : !event ? <div className="detail-grid animate-pulse" aria-label="Loading event">
      <div className="poster" /><div className="h-64 rounded-xl bg-gray-100" />
    </div> : <>
      <div className="detail-grid">
        <div className="poster"><Artwork event={event} /></div>
        <section>
          <span className="event-tag"><Icon name={event.category} />{event.category}</span>
          <h1>{event.name}</h1>
          <ul className="event-facts">
            <li><Icon name="calendar" />{times.date}</li>
            <li><Icon name="clock" /><div>{times.time}
              {times.local && <small>Your time · {times.local}</small>}</div></li>
            <li><Icon name="pin" />{event.venue}</li>
            <li><Icon name="All" />{seats(event.seats_available)}</li>
          </ul>
          <div className="detail-buy">
            <div><strong>{money(event.ticket_price_paise)}</strong>
              {event.ticket_price_paise > 0 && <span> / ticket</span>}</div>
            <button className="primary mint" disabled={!event.seats_available} onClick={() => book(event)}>
              <Icon name="All" />{event.seats_available ? 'Book tickets' : 'Sold out'}
            </button>
          </div>
        </section>
      </div>
      {event.description && <section className="detail-section">
        <h2>About this event</h2><p>{event.description}</p>
      </section>}
      {related.length > 0 && <section className="detail-section">
        <h2>You might also like</h2>
        <div className="related">{related.map(item =>
          <button key={item.id} onClick={() => explore(item)}>
            <Artwork event={item} /><strong>{item.name}</strong>
          </button>)}</div>
      </section>}
    </>}
  </main>
}
