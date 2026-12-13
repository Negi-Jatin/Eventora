import test from 'node:test'
import assert from 'node:assert/strict'
import { api } from '../src/catalog.js'
import { venueTime, startOptions, eventPayload, seatCount, posterError, generateCode } from '../src/admin.js'

const fields = {name:'  Jazz ',event_code:'JAZZ',category:'Music',venue:'Pune',description:'',
  date:'2035-01-01',time:'19:30',time_zone:'Asia/Kolkata',price:'199.99',seats:'50'}

test('creates an editable unique code and a venue-local timestamp', () => {
  assert.match(generateCode(), /^EVT-[A-Z0-9]{8}$/)
  assert.notEqual(generateCode(), generateCode())
  const body = eventPayload(fields)
  assert.equal(body.event_code,'JAZZ')
  assert.equal(body.name,'Jazz')
  assert.equal(body.starts_at,'2035-01-01T19:30:00+05:30')
  assert.equal(body.ticket_price_paise,19999)
  assert.equal(body.seats_available,50)
  assert.equal(eventPayload({...fields,price:'0'}).ticket_price_paise,0)
})

test('reject invalid prices, blank names, past times and invalid seat additions', () => {
  for (const price of ['','-1','0.001','1e4']) assert.throws(()=>eventPayload({...fields,price}))
  for (const count of ['0','-1','1.5','', '9007199254740992']) assert.throws(()=>seatCount(count))
  assert.throws(()=>eventPayload({...fields,name:'  '}))
  assert.throws(()=>eventPayload({...fields,date:'2001-01-01'}))
})

test('DST gaps are rejected and repeated times require an explicit choice', () => {
  const zone = 'America/New_York'
  assert.deepEqual(startOptions('2030-03-10','02:30',zone),[])
  const options = startOptions('2030-11-03','01:30',zone)
  assert.deepEqual(options,['2030-11-03T01:30:00-04:00','2030-11-03T01:30:00-05:00'])
  const overlap = {...fields,date:'2030-11-03',time:'01:30',time_zone:zone}
  assert.throws(()=>eventPayload(overlap))
  assert.equal(eventPayload({...overlap,choice:options[1]}).starts_at,options[1])
})

test('edit sends only changed fields and preserves seconds and inventory', () => {
  const original = {...eventPayload(fields),description:'Details',starts_at:'2035-01-01T14:00:45Z'}
  assert.equal(venueTime(original.starts_at,fields.time_zone),'2035-01-01T19:30:45')
  const edit = {...fields,time:'19:30:45',seats:'0'}
  assert.deepEqual(eventPayload(edit,original),{description:null})
  assert.deepEqual(eventPayload({...edit,description:'Details'},original),{})
})

test('poster file type and size checks', () => {
  assert.ok(posterError({name:'a.gif',size:20}))
  assert.ok(posterError({name:'a.jpg',size:5242881}))
  assert.ok(posterError({name:'a.jpg',size:0}))
  assert.equal(posterError({name:'a.webp',size:500}),'')
})

test('supports authenticated multipart upload, PATCH, and empty DELETE responses', async t => {
  const calls=[]
  t.mock.method(globalThis,'fetch',async (url,options)=>{
    calls.push(options)
    return options.method==='DELETE' ? new Response(null,{status:204}) : Response.json({ok:true})
  })
  const body=new FormData()
  body.append('poster','image')
  await api('events/id/poster',{token:'test',body})
  assert.equal(calls[0].headers.Authorization,'Bearer test')
  assert.equal(calls[0].headers['Content-Type'],undefined)
  assert.equal(calls[0].body,body)
  await api('events/id',{method:'PATCH',body:{name:'Live'}})
  assert.equal(calls[1].method,'PATCH')
  await api('events/id',{method:'DELETE'})
  assert.equal(calls[2].method,'DELETE')
})
