import { useEffect, useState } from 'react'
import type { CfStatus, DeployResult } from '../../../../shared/sitewarden'
import { askConfirm, errMsg } from '../util'

const PERMISSIONS: [string, string, string][] = [
  ['Account', 'Workers Scripts', 'Edit'],
  ['Account', 'D1', 'Edit'],
  ['Zone', 'Zone', 'Read'],
  ['Zone', 'Zone Settings', 'Edit'],
  ['Zone', 'Transform Rules', 'Edit'],
  ['Zone', 'Zone WAF', 'Edit'],
  ['Zone', 'Bot Management', 'Edit'],
  ['Zone', 'Workers Routes', 'Edit']
]

export default function CloudflarePage({ onChanged }: { onChanged: () => void }): React.JSX.Element {
  const [st, setSt] = useState<CfStatus | null>(null)
  const [tokenDraft, setTokenDraft] = useState('')
  const [accountId, setAccountId] = useState('')
  const [webhook, setWebhook] = useState('')
  const [copyKeys, setCopyKeys] = useState(true)
  const [allZones, setAllZones] = useState(false)
  const [injectGuard, setInjectGuard] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<DeployResult | null>(null)

  const load = async (): Promise<void> => {
    const s = await window.sitewarden.cfStatus()
    setSt(s)
    setAccountId(s.accountId ?? s.accounts[0]?.id ?? '')
    setAllZones(s.allZones)
    setInjectGuard(s.injectGuard)
  }
  useEffect(() => {
    void load()
  }, [])

  async function run(fn: () => Promise<void>): Promise<void> {
    setBusy(true)
    setError('')
    try {
      await fn()
    } catch (e) {
      setError(errMsg(e))
    } finally {
      setBusy(false)
    }
  }

  const connect = (): Promise<void> =>
    run(async () => {
      const s = await window.sitewarden.cfConnect(tokenDraft)
      setTokenDraft('')
      setSt(s)
      setAccountId(s.accountId ?? s.accounts[0]?.id ?? '')
    })

  const deploy = (): Promise<void> =>
    run(async () => {
      setResult(null)
      const r = await window.sitewarden.cfDeploy({ accountId, alertWebhook: webhook || undefined, copyKeys, allZones, injectGuard })
      setWebhook('')
      setResult(r)
      await load()
      onChanged()
    })

  const remove = (): Promise<void> =>
    run(async () => {
      if (!(await askConfirm('Delete the sitewarden-agent Worker from your Cloudflare account? Monitoring stops. The D1 database with history is kept; you can delete it in the Cloudflare dashboard.'))) return
      await window.sitewarden.cfRemoveAgent()
      setResult(null)
      await load()
      onChanged()
    })

  const disconnect = (): Promise<void> =>
    run(async () => {
      if (!(await askConfirm('Forget the Cloudflare token on this computer? The deployed agent keeps running.'))) return
      await window.sitewarden.cfDisconnect()
      await load()
    })

  if (!st) return <div className="page muted">Loading…</div>

  return (
    <div className="page">
      <h1>Cloudflare</h1>
      <p className="muted">
        Connect your own Cloudflare account (the free plan is enough). SiteWarden can then harden each site's Cloudflare settings and deploy a small
        monitoring agent into <b>your</b> account that runs 24/7, even when this app is closed.
      </p>
      {error && <div className="error">{error}</div>}

      <section className="card">
        <div className="row">
          <h3>1. API token</h3>
          <span className={`pill ${st.connected ? 'ok' : ''}`}>{st.connected ? 'Connected' : 'Not connected'}</span>
        </div>
        <p className="small muted">
          In Cloudflare go to My Profile &gt; API Tokens &gt; Create Token &gt; Create Custom Token, and add these permissions. Under Zone Resources
          you can limit it to the sites you add here.
        </p>
        <table className="checks small">
          <tbody>
            {PERMISSIONS.map(([scope, perm, level]) => (
              <tr key={perm}>
                <td>{scope}</td>
                <td>{perm}</td>
                <td>{level}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="small muted">
          <a
            href="https://dash.cloudflare.com/profile/api-tokens"
            onClick={(e) => {
              e.preventDefault()
              void window.sitewarden.openExternal('https://dash.cloudflare.com/profile/api-tokens')
            }}
          >
            Open Cloudflare API Tokens
          </a>{' '}
          · Missing permissions only disable the features that need them.
        </p>
        <div className="row">
          <input
            type="password"
            autoComplete="off"
            spellCheck={false}
            placeholder={st.connected ? 'Paste a new token to replace the saved one' : 'Paste API token'}
            value={tokenDraft}
            onChange={(e) => setTokenDraft(e.target.value)}
            aria-label="Cloudflare API token"
          />
          <button onClick={connect} disabled={busy || !tokenDraft.trim()}>
            {st.connected ? 'Replace' : 'Connect'}
          </button>
          {st.connected && (
            <button className="ghost" onClick={disconnect} disabled={busy}>
              Disconnect
            </button>
          )}
        </div>
      </section>

      {st.connected && (
        <section className="card">
          <div className="row">
            <h3>2. Monitoring agent</h3>
            <span className={`pill ${st.workerUrl ? 'ok' : ''}`}>{st.workerUrl ? 'Deployed' : 'Not deployed'}</span>
          </div>
          <p className="small muted">
            Deploys a Worker named <code>sitewarden-agent</code> and a D1 database to your account. Every 30 minutes it checks uptime, watches your
            homepage for new third-party scripts and (with your keys) checks Safe Browsing and URLhaus. It also collects reports from the optional
            guard script and CSP. Free plan limits apply (100,000 Worker requests a day).
          </p>
          {st.workerUrl && (
            <p className="small">
              <code>{st.workerUrl}</code> · deployed {new Date(st.deployedAt!).toLocaleString()} · covering {st.deployedSites.join(', ') || 'no sites'}
            </p>
          )}
          <div className="form">
            <label>
              Account
              <select value={accountId} onChange={(e) => setAccountId(e.target.value)}>
                {st.accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Alert webhook (optional{st.alertWebhookSet ? ', one is saved' : ''})
              <input
                type="password"
                value={webhook}
                onChange={(e) => setWebhook(e.target.value)}
                placeholder="Slack or Discord incoming webhook URL"
                autoComplete="off"
              />
            </label>
            <label className="check">
              <input type="checkbox" checked={copyKeys} onChange={(e) => setCopyKeys(e.target.checked)} />
              Copy my Safe Browsing and URLhaus keys into the Worker (stored as encrypted Worker secrets in my account)
            </label>
            <label className="check">
              <input type="checkbox" checked={allZones} onChange={(e) => setAllZones(e.target.checked)} />
              Cover every domain in this Cloudflare account. Each active zone is added as a site (ownership is proven by the zone being active in
              your account), monitored by the agent and scanned by the Oracle VM. New zones are picked up on each redeploy.
            </label>
            <label className="check">
              <input type="checkbox" checked={injectGuard} onChange={(e) => setInjectGuard(e.target.checked)} />
              Add the guard script to every covered site automatically, so you don't have to edit your pages. This adds Worker routes for each site
              (<code>site/*</code> and <code>www.site/*</code>) that pass requests through and insert the script into HTML pages.
            </label>
            {injectGuard && (
              <div className="notice-warn small">
                With routes, every request to those sites (pages, images, scripts) runs the Worker and counts toward the free plan's 100,000 requests a
                day. The routes are set to fail open: if the limit runs out, sites are served normally without the guard. Busy sites may need Workers
                Paid. A site's Content-Security-Policy must allow scripts from your workers.dev address. Needs the Workers Routes permission.
              </div>
            )}
          </div>
          <div className="row">
            <button onClick={deploy} disabled={busy || !accountId}>
              {busy ? 'Working…' : st.workerUrl ? 'Redeploy / update' : 'Deploy agent'}
            </button>
            {st.workerUrl && (
              <button className="ghost" onClick={remove} disabled={busy}>
                Remove agent
              </button>
            )}
          </div>
          <p className="small muted">
            When you verify a new domain, SiteWarden redeploys the agent for you and asks the Oracle VM to scan all your sites.
            {st.injectGuard && ' Guard script injection via Worker routes is on.'}
          </p>
          {result && (
            <ul className="steps small">
              {result.steps.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          )}
        </section>
      )}

      {st.connected && (
        <section className="card">
          <h3>3. Harden each site</h3>
          <p className="small muted">Open a domain in the sidebar and use its Protection tab to review and apply Cloudflare settings. Every change can be reverted.</p>
        </section>
      )}
    </div>
  )
}
