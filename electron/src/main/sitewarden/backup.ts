// Settings backup: a portable file holding sites, Cloudflare/scanner settings, the Cloudflare change log,
// optionally the scan history, and optionally the secrets. Secrets in the app are encrypted with the OS key
// store, which only works on this Windows account, so in the backup they are re-encrypted with a passphrase
// (scrypt + AES-256-GCM). A backup made by one version can be loaded by the same or any later version.
import { createCipheriv, createDecipheriv, randomBytes, scryptSync } from 'crypto'
import type { CfChange, Domain, ScanResult, SettingsImportResult, SettingsPreview } from '../../shared/sitewarden'
import { ALL_SECRETS, getKey, setSecret, type SecretName } from './secrets'
import { store } from './store'

export const BACKUP_FORMAT = 'sitewarden-settings'
export const BACKUP_VERSION = 1
export const MIN_PASSPHRASE = 8

/** Settings worth carrying over. 'tools' and 'autoSetupDoneAt' hold paths on this PC, so they are left out. */
const SETTING_KEYS = ['cf', 'scannerSettings', 'vm.lastImported'] as const

interface SealedSecrets {
  kdf: 'scrypt'
  n: number
  r: number
  p: number
  salt: string
  iv: string
  tag: string
  data: string
}

export interface BackupFile {
  format: typeof BACKUP_FORMAT
  version: number
  appVersion: string
  exportedAt: string
  domains: Domain[]
  settings: Record<string, unknown>
  changes: CfChange[]
  scans?: ScanResult[]
  secrets?: SealedSecrets
}

const SCRYPT = { n: 1 << 15, r: 8, p: 1 }
const AAD = Buffer.from(BACKUP_FORMAT)

function deriveKey(passphrase: string, salt: Buffer, n: number, r: number, p: number): Buffer {
  return scryptSync(passphrase, salt, 32, { N: n, r, p, maxmem: 256 * n * r + 1024 * 1024 })
}

function seal(secrets: Partial<Record<SecretName, string>>, passphrase: string): SealedSecrets {
  const salt = randomBytes(16)
  const iv = randomBytes(12)
  const key = deriveKey(passphrase, salt, SCRYPT.n, SCRYPT.r, SCRYPT.p)
  const c = createCipheriv('aes-256-gcm', key, iv)
  c.setAAD(AAD)
  const data = Buffer.concat([c.update(JSON.stringify(secrets), 'utf8'), c.final()])
  return { kdf: 'scrypt', ...SCRYPT, salt: salt.toString('base64'), iv: iv.toString('base64'), tag: c.getAuthTag().toString('base64'), data: data.toString('base64') }
}

function unseal(s: SealedSecrets, passphrase: string): Partial<Record<SecretName, string>> {
  if (s.kdf !== 'scrypt' || s.n > 1 << 20 || s.r > 32 || s.p > 16) throw new Error('This backup uses an unknown encryption setting.')
  const key = deriveKey(passphrase, Buffer.from(s.salt, 'base64'), s.n, s.r, s.p)
  try {
    const d = createDecipheriv('aes-256-gcm', key, Buffer.from(s.iv, 'base64'))
    d.setAAD(AAD)
    d.setAuthTag(Buffer.from(s.tag, 'base64'))
    const plain = Buffer.concat([d.update(Buffer.from(s.data, 'base64')), d.final()]).toString('utf8')
    return JSON.parse(plain) as Partial<Record<SecretName, string>>
  } catch {
    throw new Error('Wrong passphrase, or the backup file is damaged.')
  }
}

export interface ExportOptions {
  /** When given, secrets are included, encrypted with this passphrase. */
  passphrase?: string
  includeScans?: boolean
  appVersion: string
}

export function buildBackup(o: ExportOptions): BackupFile {
  const settings: Record<string, unknown> = {}
  for (const k of SETTING_KEYS) {
    const v = store.get(k)
    if (v !== undefined) settings[k] = v
  }
  const file: BackupFile = {
    format: BACKUP_FORMAT,
    version: BACKUP_VERSION,
    appVersion: o.appVersion,
    exportedAt: new Date().toISOString(),
    domains: store.domains(),
    settings,
    changes: store.allChanges()
  }
  if (o.includeScans) file.scans = store.allScans()
  if (o.passphrase !== undefined) {
    if (o.passphrase.length < MIN_PASSPHRASE) throw new Error(`Use a passphrase of at least ${MIN_PASSPHRASE} characters.`)
    const secrets: Partial<Record<SecretName, string>> = {}
    for (const n of ALL_SECRETS) {
      const v = getKey(n)
      if (v) secrets[n] = v
    }
    file.secrets = seal(secrets, o.passphrase)
  }
  return file
}

const HOST_RE = /^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/i

/** Parses and checks a backup file. Throws a readable error when it isn't one SiteWarden can load. */
export function parseBackup(text: string): BackupFile {
  let f: BackupFile
  try {
    f = JSON.parse(text) as BackupFile
  } catch {
    throw new Error('This is not a SiteWarden settings file.')
  }
  if (!f || f.format !== BACKUP_FORMAT || typeof f.version !== 'number') throw new Error('This is not a SiteWarden settings file.')
  if (f.version > BACKUP_VERSION) {
    throw new Error(`This settings file was made by a newer SiteWarden (${f.appVersion}). Update SiteWarden, then load it again.`)
  }
  if (!Array.isArray(f.domains) || !Array.isArray(f.changes) || typeof f.settings !== 'object' || !f.settings) {
    throw new Error('The settings file is incomplete or damaged.')
  }
  for (const d of f.domains) {
    if (typeof d?.id !== 'string' || typeof d.host !== 'string' || d.host.length > 253 || !HOST_RE.test(d.host) || typeof d.verificationToken !== 'string') {
      throw new Error('The settings file has a site entry that is not valid.')
    }
  }
  return f
}

export function preview(f: BackupFile): SettingsPreview {
  return {
    appVersion: f.appVersion,
    exportedAt: f.exportedAt,
    sites: f.domains.map((d) => d.host),
    hasSecrets: Boolean(f.secrets),
    scans: f.scans?.length ?? 0,
    cloudflare: Boolean((f.settings.cf as { workerUrl?: string } | undefined)?.workerUrl)
  }
}

/**
 * Loads a backup into this install. Sites are merged by host name (a site already here keeps its id and
 * history), settings in the file replace the current ones, and secrets are restored when the passphrase is right.
 */
export function applyBackup(f: BackupFile, passphrase?: string): SettingsImportResult {
  // Decrypt first so a wrong passphrase changes nothing.
  const secrets = f.secrets ? (passphrase ? unseal(f.secrets, passphrase) : undefined) : undefined

  const idMap = new Map<string, string>()
  let sitesAdded = 0
  for (const d of f.domains) {
    const host = d.host.toLowerCase()
    const existing = store.domainByHost(host)
    if (existing) {
      idMap.set(d.id, existing.id)
      // Keep a verification that either side has.
      if (d.verified && !existing.verified) store.upsertDomain({ ...existing, verified: true, verifiedAt: d.verifiedAt, verifiedBy: d.verifiedBy })
    } else {
      const id = store.domain(d.id) ? `${d.id}-${randomBytes(3).toString('hex')}` : d.id
      idMap.set(d.id, id)
      store.upsertDomain({
        id,
        host,
        addedAt: d.addedAt ?? new Date().toISOString(),
        verificationToken: d.verificationToken,
        verified: Boolean(d.verified),
        verifiedAt: d.verifiedAt,
        verifiedBy: d.verifiedBy
      })
      sitesAdded++
    }
  }

  for (const k of SETTING_KEYS) if (k in f.settings) store.set(k, f.settings[k])

  let changes = 0
  for (const c of f.changes) {
    const domainId = idMap.get(c.domainId)
    if (!domainId) continue
    const { id: _ignored, ...rest } = c
    if (store.restoreChange({ ...rest, domainId })) changes++
  }

  let scans = 0
  for (const s of f.scans ?? []) {
    const domainId = idMap.get(s.domainId)
    if (domainId && store.restoreScan({ ...s, domainId })) scans++
  }

  let secretsRestored = 0
  for (const n of ALL_SECRETS) {
    const v = secrets?.[n]
    if (typeof v === 'string' && v.trim()) {
      setSecret(n, v)
      secretsRestored++
    }
  }

  return {
    sitesAdded,
    sitesMerged: f.domains.length - sitesAdded,
    settings: SETTING_KEYS.filter((k) => k in f.settings).length,
    changes,
    scans,
    secrets: secretsRestored,
    secretsSkipped: Boolean(f.secrets) && !secrets
  }
}
