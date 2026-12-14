import { useState } from 'react'
import type { SettingsImportResult, SettingsPreview } from '../../../../shared/sitewarden'
import { errMsg } from '../util'

const MIN_PASS = 8

export default function BackupPage({ onImported }: { onImported: () => void }): React.JSX.Element {
  const [withSecrets, setWithSecrets] = useState(true)
  const [pass, setPass] = useState('')
  const [pass2, setPass2] = useState('')
  const [includeScans, setIncludeScans] = useState(false)
  const [exportMsg, setExportMsg] = useState('')
  const [exportErr, setExportErr] = useState('')
  const [busy, setBusy] = useState(false)

  const [preview, setPreview] = useState<SettingsPreview | null>(null)
  const [importPass, setImportPass] = useState('')
  const [importErr, setImportErr] = useState('')
  const [result, setResult] = useState<SettingsImportResult | null>(null)

  const passProblem = withSecrets ? (pass.length < MIN_PASS ? `At least ${MIN_PASS} characters.` : pass !== pass2 ? 'The passphrases do not match.' : '') : ''

  async function doExport(): Promise<void> {
    setExportMsg('')
    setExportErr('')
    setBusy(true)
    try {
      const path = await window.sitewarden.settingsExport({ passphrase: withSecrets ? pass : undefined, includeScans })
      if (path) {
        setExportMsg(`Saved to ${path}`)
        setPass('')
        setPass2('')
      }
    } catch (e) {
      setExportErr(errMsg(e))
    } finally {
      setBusy(false)
    }
  }

  async function pick(): Promise<void> {
    setImportErr('')
    setResult(null)
    try {
      setPreview(await window.sitewarden.settingsPickImport())
    } catch (e) {
      setPreview(null)
      setImportErr(errMsg(e))
    }
  }

  async function doImport(): Promise<void> {
    setImportErr('')
    setBusy(true)
    try {
      const r = await window.sitewarden.settingsApplyImport(importPass || undefined)
      setResult(r)
      setPreview(null)
      setImportPass('')
      onImported()
    } catch (e) {
      setImportErr(errMsg(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <h1>Backup &amp; restore</h1>
      <p className="muted">
        Save your Website Security setup to a file and load it into another workspace or computer. Files from the
        standalone SiteWarden app work here too, and the other way round. The file holds your sites
        and their verification, your Cloudflare and deep-scanner settings and the Cloudflare change log. You can also include your API keys and
        tokens and your scan history.
      </p>

      <section className="card">
        <h3>Save settings to a file</h3>
        <label className="row small">
          <input type="checkbox" checked={withSecrets} onChange={(e) => setWithSecrets(e.target.checked)} /> Include API keys and tokens
          (Cloudflare, Oracle agent, Safe Browsing, VirusTotal, URLhaus)
        </label>
        {withSecrets && (
          <>
            <p className="muted small">
              Keys are encrypted in the file with a passphrase you choose. You'll need it to load the file, and it can't be recovered if you
              forget it.
            </p>
            <div className="row">
              <input type="password" autoComplete="new-password" placeholder="Passphrase" value={pass} onChange={(e) => setPass(e.target.value)} aria-label="Passphrase" />
              <input type="password" autoComplete="new-password" placeholder="Repeat passphrase" value={pass2} onChange={(e) => setPass2(e.target.value)} aria-label="Repeat passphrase" />
            </div>
            {pass && passProblem && <div className="small warn">{passProblem}</div>}
          </>
        )}
        <label className="row small">
          <input type="checkbox" checked={includeScans} onChange={(e) => setIncludeScans(e.target.checked)} /> Include scan history
        </label>
        <div className="row">
          <button onClick={() => void doExport()} disabled={busy || Boolean(passProblem)}>
            Save settings file…
          </button>
        </div>
        {exportMsg && <div className="small muted">{exportMsg}</div>}
        {exportErr && <div className="error small">{exportErr}</div>}
      </section>

      <section className="card">
        <h3>Load settings from a file</h3>
        <p className="muted small">
          Moving from the standalone SiteWarden app? Save a settings file on its Backup &amp; restore page, with keys included, and choose it
          here. Sites in the file are added, or merged with sites you already have. Settings in the file replace the current ones. Files from older
          versions of SiteWarden load fine.
        </p>
        <div className="row">
          <button className="ghost" onClick={() => void pick()} disabled={busy}>
            Choose settings file…
          </button>
        </div>
        {preview && (
          <div className="card">
            <div className="small">
              Saved by SiteWarden {preview.appVersion} on {new Date(preview.exportedAt).toLocaleString()}
            </div>
            <div className="small muted">
              {preview.sites.length} site{preview.sites.length === 1 ? '' : 's'}: {preview.sites.join(', ') || 'none'}
            </div>
            <div className="small muted">
              Cloudflare agent: {preview.cloudflare ? 'yes' : 'no'} · Scans: {preview.scans} · Keys and tokens: {preview.hasSecrets ? 'yes' : 'no'}
            </div>
            {preview.hasSecrets && (
              <div className="row">
                <input
                  type="password"
                  autoComplete="off"
                  placeholder="Passphrase (leave empty to skip keys)"
                  value={importPass}
                  onChange={(e) => setImportPass(e.target.value)}
                  aria-label="Backup passphrase"
                />
              </div>
            )}
            <div className="row">
              <button onClick={() => void doImport()} disabled={busy}>
                Load these settings
              </button>
              <button className="ghost" onClick={() => setPreview(null)} disabled={busy}>
                Cancel
              </button>
            </div>
          </div>
        )}
        {importErr && <div className="error small">{importErr}</div>}
        {result && (
          <div className="small muted">
            Loaded. {result.sitesAdded} site{result.sitesAdded === 1 ? '' : 's'} added, {result.sitesMerged} already here, {result.settings}{' '}
            setting group{result.settings === 1 ? '' : 's'}, {result.secrets} key{result.secrets === 1 ? '' : 's'}, {result.scans} scan
            {result.scans === 1 ? '' : 's'} and {result.changes} Cloudflare change record{result.changes === 1 ? '' : 's'}.
            {result.secretsSkipped && ' Keys were skipped because no passphrase was given.'}
          </div>
        )}
      </section>
    </div>
  )
}
