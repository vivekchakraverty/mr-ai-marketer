// Zone helpers: listing the account's zones, proving ownership through an active zone, and Worker routes for guard injection.
// Imports only the API client and secrets so domains.ts can use it without an import cycle.
import { getKey } from '../secrets'
import { cf, cfAll } from './api'

export interface CfZone {
  id: string
  name: string
  status: string
}

/** Active zones the token can see, optionally limited to one account. */
export async function listActiveZones(t: string, accountId?: string): Promise<CfZone[]> {
  const q = accountId ? `?status=active&account.id=${encodeURIComponent(accountId)}` : '?status=active'
  const zones = await cfAll<CfZone>(t, `/zones${q}`)
  return zones.filter((z) => z.status === 'active')
}

/** The zone that host belongs to, from a list of zones (longest match wins). */
export function zoneFor(host: string, zones: CfZone[]): CfZone | undefined {
  return zones
    .filter((z) => host === z.name || host.endsWith(`.${z.name}`))
    .sort((a, b) => b.name.length - a.name.length)[0]
}

/**
 * True when host (or a parent) is an *active* zone visible to the saved Cloudflare token.
 * Pending zones don't count: anyone can add any domain to their account as pending, but a zone
 * only becomes active once its nameservers point at that account.
 */
export async function zoneVisible(host: string): Promise<boolean> {
  const t = getKey('cloudflareToken')
  if (!t) return false
  const labels = host.split('.')
  try {
    for (let i = 0; i <= labels.length - 2; i++) {
      const name = labels.slice(i).join('.')
      const zones = await cf<CfZone[]>(t, 'GET', `/zones?name=${encodeURIComponent(name)}`)
      if (zones.some((z) => z.name === name && z.status === 'active')) return true
    }
  } catch {
    // offline, revoked token or missing Zone Read: fall through
  }
  return false
}

interface Route {
  id: string
  pattern: string
  script?: string | null
}

export interface RouteSync {
  added: string[]
  kept: string[]
  removed: string[]
  conflicts: string[]
  skipped: string[]
}

/** Route patterns for one site: the host itself and its www. twin. */
export function routePatterns(site: string): string[] {
  return site.startsWith('www.') ? [`${site}/*`, `${site.slice(4)}/*`] : [`${site}/*`, `www.${site}/*`]
}

/**
 * Makes the Worker routes for `script` match `sites` exactly (pass an empty list to remove them all).
 * Routes owned by other Workers are never touched; their patterns are reported as conflicts.
 */
export async function syncGuardRoutes(t: string, accountId: string, script: string, sites: string[]): Promise<RouteSync> {
  const out: RouteSync = { added: [], kept: [], removed: [], conflicts: [], skipped: [] }
  const zones = await listActiveZones(t, accountId)
  const wanted = new Map<string, Set<string>>() // zone id -> patterns
  for (const site of sites) {
    const z = zoneFor(site, zones)
    if (!z) {
      out.skipped.push(site)
      continue
    }
    const set = wanted.get(z.id) ?? new Set<string>()
    for (const p of routePatterns(site)) {
      const host = p.slice(0, -2)
      if (host === z.name || host.endsWith(`.${z.name}`)) set.add(p)
    }
    wanted.set(z.id, set)
  }
  for (const z of zones) {
    const want = wanted.get(z.id) ?? new Set<string>()
    const routes = await cf<Route[]>(t, 'GET', `/zones/${z.id}/workers/routes`)
    for (const r of routes) {
      if (r.script === script && !want.has(r.pattern)) {
        await cf(t, 'DELETE', `/zones/${z.id}/workers/routes/${r.id}`)
        out.removed.push(r.pattern)
      }
    }
    for (const p of want) {
      const existing = routes.find((r) => r.pattern === p)
      if (existing?.script === script) out.kept.push(p)
      else if (existing) out.conflicts.push(`${p} (used by ${existing.script || 'another rule'})`)
      else {
        // Fail open: if the free plan's daily Worker limit runs out, the site is served without the Worker instead of an error page.
        await cf(t, 'POST', `/zones/${z.id}/workers/routes`, { pattern: p, script, request_limit_fail_open: true })
        out.added.push(p)
      }
    }
  }
  return out
}
