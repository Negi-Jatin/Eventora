import { useEffect, useRef, useState } from 'react'
import { api, apiOrigin, eventDate } from './catalog'
import { posterError, seatCount } from './admin'
import { Dialog } from './dialogs'
import Icon from './Icon'

export function uploadPoster(id,file,token) {
  const body = new FormData()
  body.append('poster',file)
  return api('events/'+id+'/poster',{token,body})
}

export function PosterPicker({file, select, current}) {
  const [preview,setPreview] = useState('')
  const [error,setError] = useState('')
  useEffect(() => {
    if (!file) { setPreview(''); return }
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file])
  function choose(value) {
    if (!value) return
    const issue = posterError(value)
    setError(issue)
    select(issue ? null : value)
  }
  return <div className="poster-picker">
    {(preview || current) && <img src={preview || apiOrigin + current} alt="Event poster preview"
      onError={()=>{ if (file) { select(null); setError('Choose a valid image.') } }} />}
    <label onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();choose(e.dataTransfer.files[0])}}>
      <input type="file" aria-label="Event poster" accept=".jpg,.jpeg,.png,.webp" onChange={e=>{
        choose(e.target.files[0])
        e.target.value=''
      }} />
      <span><Icon name="photo" />{file || current ? 'Choose another poster' : 'Upload poster'}</span>
      <small>JPG, PNG, WebP · Max 5 MiB</small>
    </label>
    {file && <button type="button" onClick={()=>select(null)}>Clear selection</button>}
    {error && <p role="alert">{error}</p>}
  </div>
}

export function AdminAction({type,event,token,done,close,handleError}) {
  const [latest,setLatest] = useState(null)
  const [seats,setSeats] = useState('')
  const [file,setFile] = useState(null)
  const [remove,setRemove] = useState(false)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [blocked,setBlocked] = useState(false)
  const keep = useRef(null)
  const path = 'events/'+event.id
  const destructive = type === 'delete' || remove
  const title = remove ? 'Remove poster?' : {delete:'Delete or cancel event?',poster:'Manage poster',seats:'Add seats'}[type]
  useEffect(() => {
    const controller = new AbortController()
    api('public/'+path,{signal:controller.signal}).then(data=>{
      if (!controller.signal.aborted) setLatest(data)
    }).catch(err=>{
      if (!controller.signal.aborted) setError(err.status===404?'This event is no longer available.':'Couldn’t refresh event details. Please reopen this action.')
    })
    return ()=>controller.abort()
  }, [path])
  useEffect(()=>{ if (destructive) keep.current?.focus() },[destructive,latest])
  async function submit(e) {
    e.preventDefault()
    if (!latest || busy || blocked) return
    setBusy(true)
    setError('')
    try {
      if (destructive) {
        await api(path+(remove?'/poster':''),{method:'DELETE',token})
        done(remove?'Poster removed.':'Event removed from upcoming events.')
      } else if (type === 'seats') {
        const added = await api(path+'/add-seats',{token,body:{seats:seatCount(seats)}})
        done(added.seats_added+' seats added. Now available: '+added.seats_available+'.')
      } else {
        await uploadPoster(event.id,file,token)
        done('Poster saved.')
      }
    } catch (err) {
      handleError(err)
      if (err instanceof TypeError || err.status >= 500) {
        setBlocked(true)
        setError('Couldn’t verify the change. Refresh the dashboard and check the event before retrying.')
      } else setError(err.message)
    } finally { setBusy(false) }
  }
  return <Dialog title={title} close={close} locked={busy} booking>
    <form className="admin-action" onSubmit={submit}>
      <div><h3>{latest?.name || event.name}</h3><p>{eventDate(latest || event,true)} · {(latest || event).venue}</p></div>
      {!latest && !error && <p>Refreshing event…</p>}
      {latest && type==='seats' && <>
        <p>Currently available <strong>{latest.seats_available}</strong></p>
        <label>Additional seats<input type="number" min="1" step="1" required value={seats}
          onChange={e=>setSeats(e.target.value)} /></label>
        {Number.isSafeInteger(+seats) && +seats>0 && <p>Estimated availability <strong>{latest.seats_available + Number(seats)}</strong></p>}
      </>}
      {latest && type==='poster' && !remove && <>
        <PosterPicker current={latest.poster_url} file={file} select={setFile} />
        {latest.poster_url && <button type="button" className="cancel-link" disabled={busy}
          onClick={()=>{setRemove(true);setError('')}}>Remove poster</button>}
      </>}
      {destructive && <p>{remove ? 'Remove this poster from the event?' :
        'Events with booking history will be cancelled. Events without bookings will be permanently deleted. This cannot be undone.'}</p>}
      {error && <p role="alert">{error}</p>}
      {blocked || (!latest && error) ? <button type="button" className="primary" onClick={()=>done('')}>Refresh dashboard</button> : <>
        <button type="button" className={destructive?'primary mint':''} ref={keep} disabled={busy} onClick={close}>
          {destructive ? (remove?'Keep poster':'Keep event') : 'Cancel'}</button>
        <button className={destructive?'cancel-confirm':'primary mint'} disabled={busy || !latest || (type==='poster' && !remove && !file)}>
          {busy?'Saving…':remove?'Remove poster':type==='delete'?'Delete / Cancel event':type==='poster'?'Save poster':'Add seats'}
        </button>
      </>}
    </form>
  </Dialog>
}
