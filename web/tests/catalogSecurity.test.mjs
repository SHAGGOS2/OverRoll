import assert from 'node:assert/strict'
import fs from 'node:fs'
import test from 'node:test'
import { readCatalogJson, validateOverwatchCatalog, validateRosterCatalog, validateTeamups, validateFinalsLoadouts } from '../src/catalogSecurity.ts'
import { perkTextKey } from '../src/overwatchText.ts'

const publicRoot = new URL('../public/', import.meta.url)
const read = (path) => JSON.parse(fs.readFileSync(new URL(path, publicRoot)))
const clone = (value) => structuredClone(value)
const snapshot = read('data/heroes.json')

test('all shipped catalogs pass runtime validation, resolve local art, and keep every team-up reference valid', () => {
  const overwatch = validateOverwatchCatalog(snapshot)
  assert.equal(overwatch.heroes.length, 55)
  for (const hero of overwatch.heroes) {
    for (const path of [hero.portrait, ...['minorPerks', 'majorPerks', 'stadiumPowers'].flatMap((group) => hero[group].map((perk) => perk.icon))]) assert(fs.existsSync(new URL(path, publicRoot)), path)
  }
  for (const game of ['rivals', 'valorant', 'deadlock', 'lastflag', 'thefinals', 'paladins', 'fragpunk', 'apex']) {
    const catalog = validateRosterCatalog(read(`assets/games/${game}/catalog.json`))
    for (const hero of catalog.heroes) assert(fs.existsSync(new URL(`assets/games/${game}/${hero.portrait.split('/').pop()}`, publicRoot)), `${game}/${hero.portrait}`)
  }
  const rivalIds = new Set(read('assets/games/rivals/catalog.json').heroes.map((hero) => hero.key.startsWith('rivals-') ? hero.key : `rivals-${hero.key}`))
  for (const teamup of validateTeamups(read('assets/games/rivals/teamups.json'))) for (const key of teamup.heroes) assert(rivalIds.has(key), key)
  validateFinalsLoadouts(read('assets/games/thefinals/loadouts.json'))
})

test('malformed catalogs cannot introduce active URLs, markup, duplicate IDs, unsupported roles or unbounded collections', () => {
  for (const mutate of [
    (data) => { data.heroes[0].portrait = 'https://attacker.invalid/tracker.png' },
    (data) => { data.heroes[0].minorPerks[0].icon = 'assets/perks/../payload.svg' },
    (data) => { data.heroes[0].name = '<img src=x onerror=alert(1)>' },
    (data) => { data.heroes[0].role = 'admin' },
    (data) => { data.heroes[0].key = '__proto__' },
    (data) => { data.heroes.push(data.heroes[0]) },
    (data) => { data.heroes = Array(201).fill(data.heroes[0]) },
  ]) { const data = clone(snapshot); mutate(data); assert.throws(() => validateOverwatchCatalog(data)) }
  assert.throws(() => validateTeamups({ teamups: [{ key: 'x', name: 'x', heroes: ['a', 'b'], receiver: 'outsider' }] }))
  assert.throws(() => validateFinalsLoadouts({ light: { specializations: ['x'], weapons: ['x'], gadgets: 'untrusted' } }))
})

test('JSON loading enforces the MIME type, actual streamed size and UTF-8 without trusting Content-Length', async () => {
  const json = (body, headers = {}) => new Response(body, { headers: { 'content-type': 'application/json', ...headers } })
  assert.deepEqual(await readCatalogJson(json('{"ok":true}')), { ok: true })
  await assert.rejects(readCatalogJson(new Response('<script>alert(1)</script>', { headers: { 'content-type': 'text/html' } })))
  await assert.rejects(readCatalogJson(json('[]', { 'content-length': '4000001' })))
  let cancelled = false
  const stream = new ReadableStream({
    start(controller) { controller.enqueue(new Uint8Array(2_000_000)); controller.enqueue(new Uint8Array(2_000_001)) },
    cancel() { cancelled = true },
  })
  await assert.rejects(readCatalogJson(json(stream, { 'content-length': '1' })), /large/)
  assert(cancelled)
  await assert.rejects(readCatalogJson(json(Uint8Array.from([0xff]))))
  await assert.rejects(readCatalogJson(json('{broken')))
})

test('Hudson is selectable with four localized perks; removed Wrecking Ball perks cannot reappear', () => {
  const hero = snapshot.heroes.find((item) => item.key === 'hudson')
  assert.equal(hero.role, 'damage'); assert.equal(hero.subrole, 'specialist'); assert.deepEqual(hero.gamemodes, ['quickplay'])
  const ball = snapshot.heroes.find((item) => item.key === 'wrecking-ball')
  const english = read('data/overwatch-texts/en-us.json')
  assert.deepEqual(ball.minorPerks.map((perk) => english[perkTextKey(ball.key, 'minorPerks', perk)].name), ['Pack Rat', 'Multi-Ball'])
  assert(ball.majorPerks.some((perk) => english[perkTextKey(ball.key, 'majorPerks', perk)].name === 'Steamroller'))
  assert(!ball.majorPerks.some((perk) => english[perkTextKey(ball.key, 'majorPerks', perk)].name === 'Adaptive Barrier'))
  for (const locale of ['es-mx', 'es-es', 'en-us', 'de-de', 'fr-fr', 'pt-br', 'ja-jp', 'ko-kr', 'zh-cn']) {
    const catalog = read(`data/overwatch-texts/${locale}.json`)
    for (const group of ['minorPerks', 'majorPerks']) for (const perk of hero[group]) assert(catalog[perkTextKey(hero.key, group, perk)]?.description)
  }
  const cassidy = snapshot.heroes.find((item) => item.key === 'cassidy')
  const giddyUp = cassidy.minorPerks.find((perk) => english[perkTextKey(cassidy.key, 'minorPerks', perk)].name === 'Giddy Up')
  assert.match(english[perkTextKey(cassidy.key, 'minorPerks', giddyUp)].description, /45%.*2 seconds/)
})
