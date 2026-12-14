import assert from 'node:assert/strict'
import { mkdtempSync } from 'fs'
import { tmpdir } from 'os'
import { join } from 'path'

let passed = 0
async function t(name: string, fn: () => Promise<void> | void) {
  try {
    await fn()
    passed++
    console.log('  ok  ', name)
  } catch (e) {
    console.log('  FAIL', name, '\n', e)
    process.exitCode = 1
  }
}

async function main() {
  // One "old install" directory; then a second, empty "new install" directory to load the file into.
  process.env.SW_TEST_DIR = mkdtempSync(join(tmpdir(), 'swb-'))
  const { store } = await import('../../src/main/sitewarden/store')
  const secrets = await import('../../src/main/sitewarden/secrets')
  const backup = await import('../../src/main/sitewarden/backup')

  store.upsertDomain({ id: 'd1', host: 'a.example', addedAt: '2026-01-01T00:00:00Z', verificationToken: 'tok1', verified: true, verifiedAt: '2026-01-02T00:00:00Z', verifiedBy: 'dns' })
  store.upsertDomain({ id: 'd2', host: 'b.example', addedAt: '2026-01-01T00:00:00Z', verificationToken: 'tok2', verified: false })
  store.set('cf', { accountId: 'acc', workerUrl: 'https://w.example', sites: ['a.example'], allZones: true })
  store.set('scannerSettings', { zapMinutes: 7 })
  store.set('tools', { nuclei: { path: 'C:\\x' } })
  store.addChange({ domainId: 'd1', zoneId: 'z', item: 'ssl', label: 'SSL', previous: 'off', applied: 'full', appliedAt: '2026-01-03T00:00:00Z' })
  store.addScan({ id: 's1', domainId: 'd1', host: 'a.example', startedAt: '2026-01-04T00:00:00Z', finishedAt: '2026-01-04T00:01:00Z', score: 90, grade: 'A', findings: [], checks: [], origin: 'local' })
  secrets.setSecret('cloudflareToken', 'cf-secret')
  secrets.setSecret('virusTotal', 'vt-secret')

  console.log('settings backup')
  const plain = backup.buildBackup({ appVersion: '0.3.0' })
  const full = backup.buildBackup({ appVersion: '0.3.0', passphrase: 'correct horse', includeScans: true })

  await t('export holds sites, settings and change log, leaves out machine paths and plaintext secrets', () => {
    assert.equal(plain.format, 'sitewarden-settings')
    assert.deepEqual(plain.domains.map((d) => d.host), ['a.example', 'b.example'])
    assert.ok(plain.settings.cf && plain.settings.scannerSettings)
    assert.equal('tools' in plain.settings, false)
    assert.equal(plain.changes.length, 1)
    assert.equal(plain.scans, undefined)
    assert.equal(plain.secrets, undefined)
    const text = JSON.stringify(full)
    assert.equal(text.includes('cf-secret'), false)
    assert.equal(full.scans?.length, 1)
  })
  await t('short passphrase is refused', () => {
    assert.throws(() => backup.buildBackup({ appVersion: '0.3.0', passphrase: 'short' }), /at least 8/)
  })
  await t('files that are not backups, or from a newer format, are refused', () => {
    assert.throws(() => backup.parseBackup('nope'), /not a SiteWarden/)
    assert.throws(() => backup.parseBackup('{"format":"x"}'), /not a SiteWarden/)
    assert.throws(() => backup.parseBackup(JSON.stringify({ ...plain, version: 99, appVersion: '9.0.0' })), /newer SiteWarden/)
    assert.throws(() => backup.parseBackup(JSON.stringify({ ...plain, domains: [{ id: 'x', host: 'bad host', verificationToken: 't' }] })), /not valid/)
  })

  // Simulate a fresh install: the store keeps its DB handle, so empty it rather than opening a new one.
  for (const d of store.domains()) store.removeDomain(d.id)
  for (const k of ['cf', 'scannerSettings']) store.set(k, undefined)
  secrets.clearKey('cloudflareToken')
  secrets.clearKey('virusTotal')
  // A site the new install already has, under a different id.
  store.upsertDomain({ id: 'other', host: 'b.example', addedAt: '2026-02-01T00:00:00Z', verificationToken: 'tokX', verified: false })

  const file = backup.parseBackup(JSON.stringify(full))
  await t('preview describes the file', () => {
    const p = backup.preview(file)
    assert.deepEqual(p.sites, ['a.example', 'b.example'])
    assert.equal(p.hasSecrets, true)
    assert.equal(p.cloudflare, true)
    assert.equal(p.scans, 1)
  })
  await t('wrong passphrase changes nothing', () => {
    assert.throws(() => backup.applyBackup(file, 'wrong passphrase'), /Wrong passphrase/)
    assert.equal(store.domains().length, 1)
    assert.equal(store.get('cf'), undefined)
  })
  await t('import restores sites, settings, secrets, scans and changes, merging by host', () => {
    const r = backup.applyBackup(file, 'correct horse')
    assert.equal(r.sitesAdded, 1)
    assert.equal(r.sitesMerged, 1)
    assert.equal(r.secrets, 2)
    assert.equal(r.scans, 1)
    assert.equal(r.changes, 1)
    assert.equal(secrets.getKey('cloudflareToken'), 'cf-secret')
    assert.equal((store.get('cf') as { workerUrl: string }).workerUrl, 'https://w.example')
    const b = store.domains().find((d) => d.host === 'b.example')!
    assert.equal(b.id, 'other')
    assert.equal(store.domains().find((d) => d.host === 'a.example')!.verified, true)
  })
  await t('importing the same file twice does not duplicate history', () => {
    const r = backup.applyBackup(file, 'correct horse')
    assert.equal(r.sitesAdded, 0)
    assert.equal(r.scans, 0)
    assert.equal(r.changes, 0)
  })
  await t('without a passphrase, keys are skipped but the rest loads', () => {
    secrets.clearKey('cloudflareToken')
    const r = backup.applyBackup(file)
    assert.equal(r.secretsSkipped, true)
    assert.equal(secrets.getKey('cloudflareToken'), undefined)
  })

  console.log(`\n${passed} passed`)
}
void main()
