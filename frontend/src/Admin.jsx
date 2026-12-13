import { useEffect, useState } from 'react'
import { api, eventDate, money } from './catalog'
import { Artwork } from './Artwork'

export default function Admin({token, onExpired}) {
  const [page, setPage] = useState(1)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const limit = 10
  const offset = (page - 1) * limit

  useEffect(() => {
    const controller = new AbortController()
    setResult(null)
    setError('')
    api('events/search?include_meta=true&limit=' + limit + '&offset=' + offset,
      {token, signal:controller.signal}).then(data => {
      if (controller.signal.aborted) return
      if (offset && offset >= data.total) setPage(Math.max(1, Math.ceil(data.total / limit)))
      else setResult(data)
    }).catch(err => {
      if (controller.signal.aborted) return
      if (err.status === 401) onExpired()
      else setError('Couldn’t load events.')
    })
    return () => controller.abort()
  }, [token, offset, retry])

  const pages = Math.ceil((result?.total || 0) / limit)
  const start = Math.max(1, Math.min(page - 2, pages - 4))
  return <main className="wrap py-8">
    <h2>Admin dashboard</h2>
    {error ? <div role="alert" className="empty">{error}
      <button className="primary" onClick={() => setRetry(n => n + 1)}>Retry</button>
    </div> : !result ? <p role="status">Loading events…</p> : <>
      <p className="my-4 text-sm text-gray-600">Upcoming events · {result.total}</p>
      <div className="divide-y divide-gray-200 rounded-xl border border-gray-200">
        {result.items.map(event => <a key={event.id} href={'/events/' + event.id}
          className="flex items-center gap-4 p-4 hover:bg-emerald-50">
          <div className="h-16 w-14 shrink-0 overflow-hidden rounded-lg"><Artwork event={event} /></div>
          <div className="min-w-0 wrap-anywhere">
            <strong>{event.name}</strong>
            <p className="text-sm text-gray-600">{event.venue} · {eventDate(event, true)}</p>
          </div>
          <div className="ml-auto shrink-0 text-right text-sm">
            <strong>{money(event.ticket_price_paise)}</strong>
            <p className="text-emerald-800">{event.seats_available ? event.seats_available + ' left' : 'Sold out'}</p>
          </div>
        </a>)}
        {!result.total && <p className="p-6">No upcoming events.</p>}
      </div>
      {pages > 1 && <div className="mt-5 flex flex-wrap justify-end gap-2" aria-label="Event pages">
        <button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
        {Array.from({length:Math.min(pages, 5)}, (_, i) => start + i).map(n =>
          <button key={n} className="rounded-lg px-3 py-2" aria-current={n === page ? 'page' : undefined}
            aria-pressed={n === page} onClick={() => setPage(n)}>{n}</button>)}
        <button disabled={!result.has_more} onClick={() => setPage(page + 1)}>Next</button>
      </div>}
    </>}
  </main>
}
