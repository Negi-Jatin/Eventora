import { useEffect, useRef, useState } from 'react'
import { api } from './catalog'
import { eventPayload, generateCode, startOptions, venueTime } from './admin'
import { PosterPicker, uploadPoster } from './AdminAction'
import Icon from './Icon'

const zones = Intl.supportedValuesOf?.('timeZone') || []
function initialValues(event) {
  const zone = event?.time_zone || Intl.DateTimeFormat().resolvedOptions().timeZone
  const [date,time] = event ? venueTime(event.starts_at,zone).split('T') : ['','']
  return {
    name:event?.name || '', event_code:event?.event_code || generateCode(),
    category:event?.category || '',venue:event?.venue || '',description:event?.description || '',
    price:event ? (event.ticket_price_paise/100).toFixed(2) : '',seats:'',
    time_zone:zone,date,time,choice:'',
  }
}

export default function EventEditor({token,id,handleError}) {
  const [event,setEvent] = useState(null)
  const [categories,setCategories] = useState([])
  const [error,setError] = useState('')
  useEffect(()=>{
    const controller = new AbortController()
    const {signal} = controller
    api('events/search?include_meta=true&limit=1',{token,signal})
      .then(data=>setCategories(data.categories))
      .catch(err=>{ if (!signal.aborted) handleError(err) })
    if (id) api('public/events/'+id,{signal}).then(setEvent).catch(err=>{
      if (!signal.aborted) setError(err.status===404?'Event unavailable.':'Couldn’t load this event. Please refresh.')
    })
    return ()=>controller.abort()
  },[id,token])
  return <div className="editor">
    <a href="/admin" className="admin-back"><Icon name="arrow" />Back to dashboard</a>
    <h1>{id?'Edit event':'Create event'}</h1>
    {error ? <p role="alert">{error}</p> : id && !event ? <p>Loading event…</p>
      : <EventForm event={event} categories={categories} token={token} handleError={handleError} />}
  </div>
}

function EventForm({event,categories,token,handleError}) {
  const [initial] = useState(()=>initialValues(event))
  const [values,setValues] = useState(initial)
  const [file,setFile] = useState(null)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const [saved,setSaved] = useState(null)
  const [free,setFree] = useState(event?.ticket_price_paise===0)
  const leaving = useRef(false)
  const changed = Object.keys(initial).some(key=>initial[key]!==values[key])
  const dirty = !!file || changed
  useEffect(()=>{
    function warn(e) {
      if (!leaving.current && dirty) { e.preventDefault(); e.returnValue = true }
    }
    window.addEventListener('beforeunload',warn)
    return ()=>window.removeEventListener('beforeunload',warn)
  },[dirty])
  function field(name) {
    return {value:values[name],onChange:e=>setValues({...values,[name]:e.target.value})}
  }
  function finish(message) {
    leaving.current = true
    sessionStorage.setItem('admin-notice',message)
    location.replace('/admin')
  }
  let options = []
  try { options = startOptions(values.date,values.time,values.time_zone) } catch { /* validated on submit */ }
  async function submit(e) {
    e.preventDefault()
    if (busy) return
    setError('')
    setBusy(true)
    let record = saved
    try {
      if (!record) {
        const body = eventPayload(values,event)
        if (event && !Object.keys(body).length && !file) throw new Error('No changes to save.')
        record = !Object.keys(body).length ? event : await api(event?'events/'+event.id:'events',
          {token,method:event?'PATCH':'POST',body})
        setSaved(record)
      }
      if (file) await uploadPoster(record.id,file,token)
      finish(event?'Event updated.':'Event created.')
    } catch (err) {
      handleError(err)
      if (record) setError('Event saved. Poster upload failed. '+err.message)
      else if (err instanceof TypeError || err.status >= 500) setError('Couldn’t verify the change. Check the dashboard before submitting again.')
      else setError(err.message)
    } finally { setBusy(false) }
  }
  return <form onSubmit={submit}>
    <fieldset disabled={busy || !!saved}>
      <label className="wide">Event name<input {...field('name')} required maxLength={200} /></label>
      <div><label htmlFor="event-code">Event code</label>
        <div className="code-field"><input id="event-code" {...field('event_code')} required maxLength={64} />
          <button type="button" aria-label="Generate event code" onClick={()=>setValues({...values,event_code:generateCode()})}>↻</button>
        </div><small>{event?'Editable':'Auto-generated · Editable'}</small>
      </div>
      <label>Category<input {...field('category')} list="categories" maxLength={80} placeholder="Choose or type a category" required /></label>
      <datalist id="categories">{categories.map(c=><option key={c} value={c} />)}</datalist>
      <label className="wide">Venue<input {...field('venue')} required maxLength={200} /></label>
      <label className="wide">Description <small>{values.description.length}/3000</small>
        <textarea {...field('description')} rows={3} maxLength={3000} /></label>
      <label>Event date<input {...field('date')} type="date" required /></label>
      <label>Start time<input {...field('time')} type="time" step={event ? '1' : '60'} required /></label>
      <label className="wide">Time zone<input {...field('time_zone')} list="zones" required maxLength={100} />
        <small>Enter the date and time at the venue.</small></label>
      <datalist id="zones">{[...new Set(['UTC','Asia/Kolkata',...zones])].map(z=><option value={z} key={z} />)}</datalist>
      {options.length>1 && <label className="wide">This time occurs twice. Choose the venue offset.
        <select {...field('choice')}><option value="">Select offset</option>
          {options.map(o=><option key={o} value={o}>UTC{o.slice(-6)}</option>)}</select></label>}
      <label>Ticket price (₹)<input {...field('price')} required type="number" step=".01" min="0" disabled={free} /></label>
      {event ? <div>Available seats <strong>{event.seats_available}</strong><br/><small>Use Add seats on the dashboard.</small></div>
        : <label>Available seats<input {...field('seats')} type="number" min="1" step="1" required /></label>}
      <label className="free-check"><input type="checkbox" checked={free} onChange={e=>{
        setFree(e.target.checked)
        setValues({...values,price:e.target.checked?'0':''})
      }} /> Free event</label>
    </fieldset>
    <fieldset disabled={busy}><div className="wide">Event poster
      <PosterPicker current={event?.poster_url} file={file} select={setFile} /></div></fieldset>
    {error && <p role="alert">{error}</p>}
    <div className="editor-buttons">
      {saved ? <button type="button" disabled={busy} onClick={()=>finish('Event saved without the new poster.')}>Continue to dashboard</button>
        : <a href="/admin" className="control">Cancel</a>}
      <button className="primary mint" disabled={busy || (event && !dirty) || (saved && !file)}>
        {busy?'Saving…':saved?'Retry poster upload':event?'Save changes':'Create event'}
      </button>
    </div>
  </form>
}
