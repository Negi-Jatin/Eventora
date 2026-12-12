export function eventTimes(event, viewer = Intl.DateTimeFormat().resolvedOptions().timeZone) {
  const start = new Date(event.starts_at)
  const venue = event.time_zone
  const clock = {hour:'numeric', minute:'2-digit', hour12:true, timeZoneName:'short'}
  const format = (timeZone, options) => start.toLocaleString('en-GB', {timeZone, ...options})
  const canonical = zone => new Intl.DateTimeFormat('en', {timeZone:zone}).resolvedOptions().timeZone
  return {
    date: format(venue, {dateStyle:'full'}),
    time: format(venue, clock),
    local: canonical(viewer) === canonical(venue) ? '' :
      format(viewer, {day:'numeric', month:'short', year:'numeric', ...clock}),
  }
}

export function relatedEvents(events, id) {
  return events.filter(event => event.id !== id).slice(0, 4)
}

export function seats(count) {
  if (count === 1) return 'Only 1 seat left'
  if (count > 0 && count <= 5) return 'Only ' + count + ' seats left'
  return count + ' seats available'
}
