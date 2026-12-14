import { useCallback, useEffect, useState } from 'react'
import type { Domain } from '../../../shared/sitewarden'
import { blogPublisherApi } from '../api/blogPublisher'
import BackupPage from '../sitewarden/components/BackupPage'
import CloudflarePage from '../sitewarden/components/CloudflarePage'
import DomainView from '../sitewarden/components/DomainView'
import OraclePage from '../sitewarden/components/OraclePage'
import ScannersPage from '../sitewarden/components/ScannersPage'
import Settings from '../sitewarden/components/Settings'
import SetupBanner from '../sitewarden/components/SetupBanner'
import { errMsg, onQuestion, type Question } from '../sitewarden/util'
import '../sitewarden/styles.css'

type Page = 'welcome' | 'cloudflare' | 'scanners' | 'oracle' | 'keys' | 'backup'
type View = { page: Page } | { domainId: string }

const PAGES: [Page, string][] = [
  ['cloudflare', 'Cloudflare'],
  ['scanners', 'Deep scanners'],
  ['oracle', 'Oracle agent'],
  ['keys', 'API keys'],
  ['backup', 'Backup & restore']
]

/** Hosts of the sites already connected in Distribute, so they don't have to be typed again. */
async function connectedHosts(): Promise<string[]> {
  const sites = await blogPublisherApi.sites()
  return sites.flatMap((s) => {
    try {
      return [new URL(s.url).hostname.toLowerCase()]
    } catch {
      return []
    }
  })
}

/** Website Security: SiteWarden's checks, fixes and monitoring for sites the user owns. */
export default function Security(): React.JSX.Element {
  const [domains, setDomains] = useState<Domain[]>([])
  const [view, setView] = useState<View>({ page: 'welcome' })
  const [input, setInput] = useState('')
  const [error, setError] = useState('')
  const [hosts, setHosts] = useState<string[]>([])
  const [question, setQuestion] = useState<Question | null>(null)

  const refresh = useCallback(async () => setDomains(await window.sitewarden.listDomains()), [])
  useEffect(() => {
    void refresh()
    // Only a shortcut, so an engine that isn't answering just means no suggestions.
    void connectedHosts().then(setHosts, () => undefined)
    return onQuestion(setQuestion)
  }, [refresh])

  async function add(host: string): Promise<void> {
    setError('')
    try {
      const d = await window.sitewarden.addDomain(host)
      setInput('')
      await refresh()
      setView({ domainId: d.id })
    } catch (err) {
      setError(errMsg(err))
    }
  }

  function answer(yes: boolean): void {
    question?.answer(yes)
    setQuestion(null)
  }

  const open = (page: Page) => (): void => setView({ page })
  const page = 'page' in view ? view.page : null
  const current = 'domainId' in view ? domains.find((d) => d.id === view.domainId) : undefined
  const bare = (h: string): string => h.replace(/^www\./, '')
  const suggestions = [...new Set(hosts)].filter((h) => !domains.some((d) => bare(d.host) === bare(h)))

  return (
    <div className="sitewarden">
      <aside className="sidebar">
        <div>
          <div className="eyebrow">Security</div>
          <div className="brand">Lock up the beach hut</div>
        </div>
        <form
          className="add"
          onSubmit={(e) => {
            e.preventDefault()
            void add(input)
          }}
        >
          <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="example.com" aria-label="Website to add" />
          <button type="submit" disabled={!input.trim()}>
            Add
          </button>
        </form>
        {error && <div className="error small">{error}</div>}
        <nav className="domains">
          {domains.map((d) => (
            <button key={d.id} className={`domain ${current?.id === d.id ? 'active' : ''}`} onClick={() => setView({ domainId: d.id })}>
              <span className={`dot ${d.verified ? 'ok' : 'pending'}`} title={d.verified ? 'Verified' : 'Not verified'} />
              {d.host}
            </button>
          ))}
          {!domains.length && <p className="muted small">Add a website you own to get started.</p>}
        </nav>
        {suggestions.length > 0 && (
          <div>
            <div className="muted small">Connected in Distribute</div>
            {suggestions.map((h) => (
              <button key={h} className="domain" onClick={() => void add(h)}>
                + {h}
              </button>
            ))}
          </div>
        )}
        <div className="pages">
          {PAGES.map(([id, name]) => (
            <button key={id} className={`domain ${page === id ? 'active' : ''}`} onClick={open(id)}>
              {name}
            </button>
          ))}
        </div>
      </aside>
      <section className="content">
        <SetupBanner onOpenScanners={open('scanners')} />
        {page === 'keys' && <Settings />}
        {page === 'backup' && <BackupPage onImported={() => void refresh()} />}
        {page === 'scanners' && <ScannersPage />}
        {page === 'oracle' && <OraclePage onOpenCloudflare={open('cloudflare')} />}
        {page === 'cloudflare' && <CloudflarePage onChanged={() => void refresh()} />}
        {current && (
          <DomainView
            key={current.id}
            domain={current}
            onChanged={refresh}
            onRemoved={async () => {
              await refresh()
              setView({ page: 'welcome' })
            }}
            onOpenCloudflare={open('cloudflare')}
            onOpenScanners={open('scanners')}
            onOpenOracle={open('oracle')}
          />
        )}
        {page === 'welcome' && (
          <div className="page">
            <h1>Check your website's security</h1>
            <p className="muted">
              Finds common security problems on a website you own, explains each one in plain language and gives you the exact fix.
            </p>
            <ol className="guide">
              <li>Add a website you own on the left.</li>
              <li>Prove it's yours with a DNS record or a meta tag, or through your Cloudflare account.</li>
              <li>
                Optional: add free <b>API keys</b> for the malware and blacklist checks.
              </li>
              <li>Run a scan and follow the fix steps for each finding.</li>
            </ol>
            <p className="muted small">
              Keys are encrypted with your operating system's key store and only sent to the service they belong to. Website Security is powered
              by{' '}
              <a
                href="https://github.com/vivekchakraverty/sitewarden"
                onClick={(e) => {
                  e.preventDefault()
                  void window.sitewarden.openExternal('https://github.com/vivekchakraverty/sitewarden')
                }}
              >
                SiteWarden
              </a>
              .
            </p>
          </div>
        )}
      </section>
      {question && (
        <div className="ask" onClick={() => answer(false)}>
          <div className="card" role="alertdialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <p>{question.text}</p>
            <div className="row">
              <span className="spacer" />
              <button className="ghost" onClick={() => answer(false)}>
                Cancel
              </button>
              <button autoFocus onClick={() => answer(true)}>
                Continue
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
