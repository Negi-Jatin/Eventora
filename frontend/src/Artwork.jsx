import { useState } from 'react'
import { apiOrigin } from './catalog'
import Icon from './Icon'

export function Artwork({ event, banner = false }) {
  const [failed, setFailed] = useState('')
  const poster = event.poster_url
  if (poster && failed !== poster) {
    return <img className="artwork" loading={banner ? 'eager' : 'lazy'} src={apiOrigin + poster} alt="" onError={() => setFailed(poster)} />
  }
  if (banner) return null
  return <div className={'artwork fallback ' + event.category.toLowerCase().replace(/[^a-z]/g, '')}>
    <Icon name={event.category} size={58} />{event.category}
  </div>
}
