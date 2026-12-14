// What changed when SiteWarden moved into this app: where its data lives, letting go of the database, and
// never downloading a scanner by itself.
import assert from 'node:assert/strict'
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'fs'
import { tmpdir } from 'os'
import { join } from 'path'

const importDir = mkdtempSync(join(tmpdir(), 'sw-import-'))
const workspace = mkdtempSync(join(tmpdir(), 'sw-workspace-'))
process.env.SW_TEST_DIR = importDir

const { store, dataDir } = await import('../../src/main/sitewarden/store')
const secrets = await import('../../src/main/sitewarden/secrets')
const tools = await import('../../src/main/sitewarden/tools/manager')
const auto = await import('../../src/main/sitewarden/tools/autosetup')
const { activeScan } = await import('../../src/main/sitewarden/scanners')

// The app picks its workspace after these modules are imported.
assert.equal(existsSync(join(importDir, 'sitewarden')), false, 'importing must not open a database')
process.env.SW_TEST_DIR = workspace
console.log('  ok   importing opens nothing, so the active workspace decides where data goes')

secrets.setKey('virusTotal', 'k'.repeat(40))
assert.equal(secrets.getKey('virusTotal'), 'k'.repeat(40))
store.upsertDomain({ id: 'd', host: 'mysite.com', addedAt: 'now', verificationToken: 't', verified: true })
assert.equal(dataDir(), join(workspace, 'sitewarden'))
assert.ok(existsSync(join(dataDir(), 'sitewarden.db')) && existsSync(join(dataDir(), 'sitewarden-keys.json')))
assert.equal(activeScan('d'), null)
console.log('  ok   sites and keys are saved in the workspace')

await new Promise((r) => setTimeout(r, 1400))
assert.equal(existsSync(join(dataDir(), 'sitewarden.db-wal')), false, 'the database is released when idle')
rmSync(join(dataDir(), 'sitewarden.db')) // Windows refuses this while a connection is open
assert.equal(store.domains().length, 0, 'and is opened again on the next use')
console.log('  ok   the database file can be replaced by a restore while the app runs')

const states: unknown[] = []
const hooks = { progress: () => undefined, state: (s: unknown) => void states.push(s) }
assert.equal(auto.templatesDue(), false)
await auto.runAutoSetup(hooks)
assert.equal(states.length, 0, 'no scanner installed: nothing is downloaded')
const bin = join(tools.toolsDir(), 'nuclei-fake')
mkdirSync(tools.toolsDir(), { recursive: true })
writeFileSync(bin, '')
store.set('tools', { nuclei: { version: '1', path: bin }, templatesAt: new Date().toISOString() })
assert.equal(auto.templatesDue(), false, 'fresh templates are left alone')
store.set('tools', { nuclei: { version: '1', path: bin }, templatesAt: '2020-01-01T00:00:00Z' })
assert.equal(auto.templatesDue(), true)
const real = join(tools.toolsDir(), 'nuclei', '3.0.0')
mkdirSync(real, { recursive: true })
writeFileSync(join(real, process.platform === 'win32' ? 'nuclei.exe' : 'nuclei'), '')
store.set('tools', undefined)
assert.ok(tools.nucleiPath()?.includes('3.0.0'), 'a scanner on disk is found after a restore forgets it')
console.log('  ok   scanners are never installed by themselves; only old templates are refreshed')

const { exposureCheck } = await import('../../src/main/sitewarden/scanners/exposure')
const out = await exposureCheck.run({ host: 'nothing-here.invalid', key: () => undefined, signal: new AbortController().signal, note: () => undefined })
assert.ok(!Array.isArray(out) && /could not be reached/.test(out.skipped))
console.log('  ok   a site that cannot be reached is skipped, not reported as having no exposed files')
