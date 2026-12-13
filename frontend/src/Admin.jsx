import { useEffect, useState } from 'react'
import { api, money, searchParams } from './catalog'
import { eventTimes } from './details'
import { Artwork } from './Artwork'
import Icon from './Icon'
import EventEditor from './EventEditor'
import { AdminAction } from './AdminAction'
import './admin.css'

const limit = 10
const editId = location.pathname.match(/^\/admin\/edit\/([^/]+)/)?.[1]
const creating = location.pathname.startsWith('/admin/new')

export default function Admin({token, onExpired, Filters}) {
  const [denied, setDenied] = useState(false)
  function handleError(err) {
    if (err.status === 401) onExpired()
    if (err.status === 403) setDenied(true)
  }
  if (denied) return <main className="empty" role="alert">Admin access required.
    <button className="primary" onClick={onExpired}>Sign in again</button></main>
  return <main className="wrap admin">
    {creating || editId ? <EventEditor id={editId} token={token} handleError={handleError} />
      : <Dashboard token={token} handleError={handleError} Filters={Filters} />}
  </main>
}

function Dashboard({token, handleError, Filters}) {
  const [filters,setFilters] = useState({})
  const [page,setPage] = useState(1)
  const [result,setResult] = useState(null)
  const [stats,setStats] = useState([])
  const [loading,setLoading] = useState(true)
  const [error,setError] = useState('')
  const [notice,setNotice] = useState(() => sessionStorage.getItem('admin-notice'))
  const [menu,setMenu] = useState(null)
  const [modal,setModal] = useState(null)
  const [revision,refresh] = useState(0)
  const offset = (page - 1) * limit
  const active = ['from','to','min','max','open'].some(key => filters[key])
  function update(values) {
    setFilters(old => ({...old,...values}))
    setPage(1)
    setMenu(null)
  }
  function done(message) {
    setModal(null)
    setNotice(message)
    refresh(n => n + 1)
  }
  useEffect(() => {
    sessionStorage.removeItem('admin-notice')
    const close = () => setMenu(null)
    const escape = e => { if (e.key === 'Escape') close() }
    document.addEventListener('click',close)
    document.addEventListener('keydown',escape)
    return () => {
      document.removeEventListener('click',close)
      document.removeEventListener('keydown',escape)
    }
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    const path = 'events/search?include_meta=true&limit=1'
    Promise.all([api(path,{token,signal}), api(path+'&available_only=true',{token,signal})])
      .then(([all,open]) => {
        if (!signal.aborted) setStats([all.total,open.total,Math.max(0,all.total-open.total)])
      }).catch(err => { if (!signal.aborted) { setStats([]); handleError(err) } })
    return () => controller.abort()
  }, [revision,token])

  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    setLoading(true)
    setError('')
    const timer = setTimeout(async () => {
      try {
        const query = searchParams(filters,offset)
        query.set('limit',limit)
        const data = await api('events/search?' + query,{token,signal})
        if (signal.aborted) return
        if (offset && offset >= data.total) setPage(Math.max(1,Math.ceil(data.total/limit)))
        else setResult(data)
      } catch (err) {
        if (!signal.aborted) {
          handleError(err)
          setError(err.status === 422 ? err.message : 'Couldn’t load events.')
        }
      } finally {
        if (!signal.aborted) setLoading(false)
      }
    }, filters.q ? 350 : 0)
    return () => { clearTimeout(timer); controller.abort() }
  }, [filters,offset,revision,token])

  const pages = Math.ceil((result?.total || 0) / limit)
  const start = Math.max(1, Math.min(page - 2, pages - 4))
  return <>
    <div className="admin-title"><h1>Manage events</h1>
      <a className="primary mint" href="/admin/new"><Icon name="plus" />Create event</a>
    </div>
    <div className="admin-stats">
      {['Upcoming events','Available events','Sold out'].map((label,i) =>
        <div key={label}><Icon name={['calendar','All','sold'][i]} size={24} />
          <div>{label}<strong>{stats[i] ?? '—'}</strong></div></div>)}
    </div>
    {notice && <p role="status" className="booking-notice">{notice}</p>}
    <div className="admin-tools">
      <label><Icon name="search" /><input type="search" aria-label="Search events" maxLength={200}
        placeholder="Search events..." value={filters.q || ''} onChange={e=>update({q:e.target.value})} /></label>
      <select aria-label="Category" value={filters.category || ''} onChange={e=>update({category:e.target.value})}>
        <option value="">Category</option>
        {result?.categories.map(c=><option key={c}>{c}</option>)}
      </select>
      <button className="control" aria-pressed={active} onClick={()=>setModal({type:'filters'})}>
        <Icon name="filter" />Filters</button>
      <select aria-label="Sort by" value={filters.sort || ''} onChange={e=>update({sort:e.target.value})}>
        <option value="">Earliest</option><option value="low">Price ↑</option><option value="high">Price ↓</option>
      </select>
    </div>
    {Object.values(filters).some(Boolean) && <button className="reset" onClick={()=>{setPage(1);setFilters({})}}>Clear filters <Icon name="close" size={16} /></button>}
    {error ? <div role="alert" className="empty">{error}
      <button className="primary" onClick={()=>refresh(n=>n+1)}>Retry</button></div>
    : loading ? <div className="ticket-skeleton animate-pulse" aria-label="Loading events" />
    : !result?.total ? <p className="empty">No upcoming events match.</p> : <>
      <div className="admin-list">
        <div className="admin-row headings"><span>Event</span><span>Date & time</span><span>Price</span><span>Seats</span><span>Actions</span></div>
        {result.items.map(event=>{
          const times = eventTimes(event)
          const open = menu === event.id
          const url = '/events/' + event.id
          return <article key={event.id} className="admin-row">
            <a href={url} className="admin-event"><div><Artwork event={event} /></div>
              <div><strong>{event.name}</strong><small>{event.venue}</small></div></a>
            <div>{times.date.split(', ').pop()}<small>{times.time}</small></div>
            <strong>{money(event.ticket_price_paise)}</strong>
            <div><span className={'seat-badge ' + (!event.seats_available ? 'sold' : event.seats_available <= 10 ? 'few' : '')}>
              {event.seats_available ? event.seats_available+' left' : 'Sold out'}</span></div>
            <div className="row-actions">
              <button className="control" aria-label={'Actions for '+event.name} aria-expanded={open}
                onClick={e=>{e.stopPropagation(); setMenu(open ? null : event.id)}}><Icon name="dots" /></button>
              {open && <><button className="menu-shade" aria-label="Close actions" onClick={()=>setMenu(null)} />
              <div className="action-list">
                <a href={url}><Icon name="eye" />View event</a>
                <a href={'/admin/edit/'+event.id}><Icon name="edit" />Edit event</a>
                <button onClick={()=>setModal({type:'seats',event})}><Icon name="plus" />Add seats</button>
                <button onClick={()=>setModal({type:'poster',event})}><Icon name="photo" />Manage poster</button>
                <button onClick={()=>setModal({type:'delete',event})}><Icon name="trash" />Delete / Cancel event</button>
              </div></>}
            </div>
          </article>
        })}
      </div>
      <div className="admin-pages">
        <span>Showing {offset+1}–{offset+result.items.length} of {result.total}</span>
        <button aria-label="Previous" disabled={page === 1} onClick={()=>setPage(page-1)}>‹</button>
        {Array.from({length:Math.min(pages,5)},(_,i)=>start+i).map(n=>
          <button key={n} aria-current={n===page?'page':undefined} aria-pressed={n===page} onClick={()=>setPage(n)}>{n}</button>)}
        <button aria-label="Next" disabled={!result.has_more} onClick={()=>setPage(page+1)}>›</button>
      </div>
    </>}
    {modal?.type === 'filters' ? <Filters filters={filters} update={update} close={()=>setModal(null)} />
      : modal && <AdminAction {...modal} token={token} done={done} close={()=>setModal(null)} handleError={handleError} />}
  </>
}
