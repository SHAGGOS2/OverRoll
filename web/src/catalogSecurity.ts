const MAX_CATALOG_BYTES = 4_000_000
const keyPattern = /^[a-z0-9]+(?:-[a-z0-9]+)*$/
const reservedKeys = new Set(['__proto__', 'prototype', 'constructor'])

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid catalog object')
  return value as Record<string, unknown>
}

function text(value: unknown, maximum = 300): string {
  if (typeof value !== 'string' || !value.trim() || value.length > maximum || /<[a-z/][^>]*>/i.test(value)) throw new Error('Invalid catalog text')
  return value
}

function key(value: unknown): string {
  const result = text(value, 100)
  if (!keyPattern.test(result) || reservedKeys.has(result)) throw new Error('Invalid catalog key')
  return result
}

function list(value: unknown, maximum: number): unknown[] {
  if (!Array.isArray(value) || value.length > maximum) throw new Error('Invalid catalog list')
  return value
}

function imagePath(value: unknown, prefix = ''): string {
  const path = text(value, 240)
  if (!path.startsWith(prefix) || !/^[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_-]+)*\.(?:png|jpe?g|webp|svg|gif)$/i.test(path)) throw new Error('Invalid catalog image')
  return path
}

function unique<T extends { key: string }>(items: T[]): T[] {
  if (new Set(items.map((item) => item.key)).size !== items.length) throw new Error('Duplicate catalog keys')
  return items
}

export async function readCatalogJson(response: Response): Promise<unknown> {
  if (!response.ok || !/^application\/(?:[a-z0-9.+-]*\+)?json(?:\s*;|$)/i.test(response.headers.get('content-type') ?? '')) throw new Error('Catalog response unavailable')
  if (Number(response.headers.get('content-length')) > MAX_CATALOG_BYTES) {
    await response.body?.cancel()
    throw new Error('Catalog too large')
  }
  const reader = response.body?.getReader()
  if (!reader) throw new Error('Catalog body unavailable')
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let bytes = 0, source = ''
  try {
    for (;;) {
      const chunk = await reader.read()
      if (chunk.done) break
      bytes += chunk.value.byteLength
      if (bytes > MAX_CATALOG_BYTES) {
        await reader.cancel()
        throw new Error('Catalog too large')
      }
      source += decoder.decode(chunk.value, { stream: true })
    }
    source += decoder.decode()
    return JSON.parse(source) as unknown
  } finally { reader.releaseLock() }
}

function perks(value: unknown) {
  return list(value, 48).map((raw) => {
    const row = record(raw)
    return { name: text(row.name), description: text(row.description, 6000), icon: imagePath(row.icon, 'assets/perks/') }
  })
}

export function validateOverwatchCatalog(raw: unknown) {
  const payload = record(raw)
  const heroes = unique(list(payload.heroes, 200).map((rawHero) => {
    const hero = record(rawHero)
    const role = hero.role
    if (role !== 'tank' && role !== 'damage' && role !== 'support') throw new Error('Invalid hero role')
    const gamemodes = list(hero.gamemodes, 2).map(key)
    if (!gamemodes.length || gamemodes.some((mode) => mode !== 'quickplay' && mode !== 'stadium')) throw new Error('Invalid hero modes')
    return { key: key(hero.key), name: text(hero.name), role: role as 'tank' | 'damage' | 'support', subrole: key(hero.subrole), portrait: imagePath(hero.portrait, 'assets/heroes/'), gamemodes, minorPerks: perks(hero.minorPerks), majorPerks: perks(hero.majorPerks), stadiumPowers: perks(hero.stadiumPowers) }
  }))
  if (!heroes.length) throw new Error('Empty hero catalog')
  return { source: text(payload.source, 2000), updatedAt: text(payload.updatedAt, 100), heroes }
}

export function validateRosterCatalog(raw: unknown) {
  const payload = record(raw)
  const heroes = unique(list(payload.heroes, 500).map((rawHero) => {
    const hero = record(rawHero)
    return { key: key(hero.key), name: text(hero.name), role: key(hero.role), portrait: imagePath(hero.portrait) }
  }))
  if (!heroes.length) throw new Error('Empty game catalog')
  return { heroes }
}

export function validateTeamups(raw: unknown) {
  const payload = record(raw)
  return unique(list(payload.teamups, 500).map((rawTeamup) => {
    const row = record(rawTeamup), heroes = list(row.heroes, 16).map(key)
    if (heroes.length < 2 || new Set(heroes).size !== heroes.length) throw new Error('Invalid team-up members')
    const receiver = row.receiver === undefined ? undefined : key(row.receiver)
    const anchor = row.anchor === undefined ? undefined : key(row.anchor)
    if (receiver && !heroes.includes(receiver) || anchor && !heroes.includes(anchor)) throw new Error('Invalid team-up relationship')
    return { key: key(row.key), name: text(row.name), heroes, receiver, anchor }
  }))
}

export function validateFinalsLoadouts(raw: unknown) {
  const payload = record(raw)
  return Object.fromEntries(['light', 'medium', 'heavy'].map((role) => {
    const row = record(payload[role])
    const choices = Object.fromEntries(['specializations', 'weapons', 'gadgets'].map((group) => {
      const values = list(row[group], 64).map((value) => text(value, 150))
      if (!values.length || new Set(values).size !== values.length || group === 'gadgets' && values.length < 3) throw new Error('Invalid loadout choices')
      return [group, values]
    })) as { specializations: string[]; weapons: string[]; gadgets: string[] }
    return [role, choices]
  }))
}
