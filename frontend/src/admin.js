export function generateCode() {
  return 'EVT-' + crypto.getRandomValues(new Uint32Array(1))[0].toString(16).padStart(8,'0').toUpperCase()
}

export function venueTime(instant, timeZone) {
  const formatter = new Intl.DateTimeFormat('sv-SE', {
    timeZone, year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',
    minute:'2-digit',second:'2-digit',hourCycle:'h23',
  })
  return formatter.format(new Date(instant)).replace(' ', 'T')
}

export function startOptions(date, time, zone) {
  if (!date || !time || !zone) return []
  const local = date + 'T' + time + (time.length === 5 ? ':00' : '')
  const base = Date.parse(local + 'Z')
  if (!Number.isFinite(base)) return []
  // Try offsets on both sides of a clock change. Round-trip to reject skipped times.
  const options = new Set()
  for (const delta of [-86400000, 0, 86400000]) {
    const sample = base + delta
    const minutes = (Date.parse(venueTime(sample,zone) + 'Z') - sample) / 60000
    const pad = n => String(n).padStart(2,'0')
    const offset = (minutes < 0 ? '-' : '+') + pad(Math.floor(Math.abs(minutes)/60)) + ':' + pad(Math.abs(minutes)%60)
    if (venueTime(local + offset,zone) === local) options.add(local + offset)
  }
  return [...options]
}

export function seatCount(value) {
  if (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value)) || Number(value) < 1) {
    throw new Error('Enter at least one seat as a whole number.')
  }
  return Number(value)
}

export function eventPayload(fields, original) {
  const body = {}
  for (const key of ['event_code','name','venue','category','description']) {
    const value = fields[key].trim()
    if (!value && key !== 'description') throw new Error('Enter an event name, code, venue and category.')
    if (!original || (value || null) !== original[key]) body[key] = value || null
  }
  const [rupees, fraction=''] = fields.price.split('.')
  const paise = Number(rupees + fraction.padEnd(2,'0'))
  if (!/^\d+(\.\d{1,2})?$/.test(fields.price) || !Number.isSafeInteger(paise)) {
    throw new Error('Enter a non-negative price with up to two decimal places.')
  }
  if (paise !== original?.ticket_price_paise) body.ticket_price_paise = paise
  if (!original) body.seats_available = seatCount(fields.seats)
  const local = fields.date + 'T' + fields.time + (fields.time.length === 5 ? ':00' : '')
  if (!original || original.time_zone !== fields.time_zone ||
      venueTime(original.starts_at, original.time_zone) !== local ||
      (fields.choice && Date.parse(fields.choice) !== Date.parse(original.starts_at))) {
    try {
      new Intl.DateTimeFormat('en', {timeZone:fields.time_zone})
    } catch {
      throw new Error('Choose a valid time zone such as Asia/Kolkata.')
    }
    const options = startOptions(fields.date, fields.time, fields.time_zone)
    if (!options.length) throw new Error('This time does not exist in the selected time zone.')
    if (options.length > 1 && !options.includes(fields.choice)) throw new Error('Choose a UTC offset for this repeated time.')
    body.starts_at = options.length === 1 ? options[0] : fields.choice
    if (Date.parse(body.starts_at) <= Date.now()) throw new Error('Choose a future event date and time.')
    body.time_zone = fields.time_zone
  }
  return body
}

export function posterError(file) {
  if (!/\.(png|jpe?g|webp)$/i.test(file.name)) return 'Choose a JPEG, PNG or WebP image.'
  if (!file.size || file.size > 5 * 1024 ** 2) return 'Choose a non-empty image up to 5 MiB.'
  return ''
}
