import { useState } from 'react'
import { blogPublisherApi, type BlogSite, type HtmlConnection, type HtmlProtocol } from '../api/blogPublisher'
import { label, primaryButton, secondaryButtonSmall, select, textInput, textarea } from '../styles/styleKit'
import SegmentedControl from './SegmentedControl'

const KINDS = ['WordPress', 'HTML website'] as const

const PROTOCOLS: { value: HtmlProtocol; label: string }[] = [
  { value: 'sftp', label: 'SFTP' },
  { value: 'ftps', label: 'FTPS (encrypted FTP)' },
  { value: 'ftp', label: 'FTP (not encrypted)' },
  { value: 'github', label: 'GitHub repository' }
]

const EMPTY: HtmlConnection = {
  protocol: 'sftp',
  host: '',
  port: null,
  username: '',
  root: '',
  blogPath: 'blog',
  repo: '',
  branch: 'main',
  template: ''
}

const hint = { font: "600 11.5px/1.55 'Quicksand'", color: 'var(--ink-faint)', marginTop: 5 } as const
const row = { display: 'flex', gap: 12 } as const

interface FieldProps {
  id: string
  name: string
  flex?: number
  value: string | number
  onChange: (value: string) => void
  placeholder?: string
  type?: string
  note?: string
}

function Field({ id, name, flex = 1, value, onChange, placeholder, type = 'text', note }: FieldProps): React.JSX.Element {
  return (
    <div style={{ flex }}>
      <label style={label} htmlFor={id}>
        {name}
      </label>
      <input
        id={id}
        type={type}
        autoComplete="off"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        style={textInput}
        placeholder={placeholder}
      />
      {note && <div style={hint}>{note}</div>}
    </div>
  )
}

interface Props {
  site: BlogSite | null
  onClose: () => void
  /** Called with the saved site, which the caller then verifies. */
  onSaved: (site: BlogSite) => void
}

export default function BlogSiteModal({ site, onClose, onSaved }: Props): React.JSX.Element {
  const [kind, setKind] = useState<BlogSite['kind']>(site?.kind ?? 'wordpress')
  const [name, setName] = useState(site?.name ?? '')
  const [url, setUrl] = useState(site?.url ?? '')
  const [html, setHtml] = useState<HtmlConnection>({ ...EMPTY, ...(site?.kind === 'html' ? site.config : {}) })
  const [useKey, setUseKey] = useState(false)
  const [secret, setSecret] = useState('')
  const [showTemplate, setShowTemplate] = useState(Boolean(site?.config.template))
  const [pluginNote, setPluginNote] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const isGithub = html.protocol === 'github'
  const keepsSecret = Boolean(site?.hasSecret)
  const secretPlaceholder = keepsSecret ? 'Saved. Leave blank to keep it.' : ''
  const secretName = kind === 'wordpress' ? 'Connection key' : isGithub ? 'Access token' : useKey ? 'Private key' : 'Password'

  function set<K extends keyof HtmlConnection>(field: K, value: HtmlConnection[K]): void {
    setHtml((current) => ({ ...current, [field]: value }))
  }

  async function savePlugin(): Promise<void> {
    setPluginNote('')
    try {
      if (await blogPublisherApi.savePlugin()) {
        setPluginNote('Saved. Upload that zip in WordPress as it is, without unzipping it.')
      }
    } catch (err) {
      setPluginNote(err instanceof Error ? err.message : String(err))
    }
  }

  async function save(): Promise<void> {
    if (!name.trim() || !url.trim()) {
      setError('Enter a name and the website address.')
      return
    }
    if (!secret.trim() && !keepsSecret) {
      setError(`Enter the ${secretName.toLowerCase()}.`)
      return
    }
    setSaving(true)
    setError('')
    try {
      const input = { kind, name, url, secret, html: kind === 'html' ? html : undefined }
      onSaved(await blogPublisherApi.saveSite(input, site?.id))
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setSaving(false)
    }
  }

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(43, 36, 32, 0.45)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 60
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={site ? 'Edit site' : 'Connect a site'}
        style={{
          width: 600,
          maxHeight: '88vh',
          overflowY: 'auto',
          background: 'var(--surface)',
          border: '2.5px solid var(--border)',
          borderRadius: 22,
          padding: 32,
          boxShadow: '9px 10px 0 rgba(43,36,32,.22)',
          display: 'flex',
          flexDirection: 'column',
          gap: 16
        }}
      >
        <div style={{ font: "700 26px 'Kalam'", color: 'var(--ink)' }}>{site ? 'Edit site' : 'Connect a site'}</div>

        {!site && (
          <SegmentedControl
            options={KINDS}
            value={kind === 'wordpress' ? KINDS[0] : KINDS[1]}
            onChange={(v) => {
              setKind(v === KINDS[0] ? 'wordpress' : 'html')
              setSecret('')
              setError('')
            }}
          />
        )}

        {kind === 'wordpress' && (
          <div
            style={{
              border: '2px dashed var(--border-soft)',
              borderRadius: 14,
              padding: '12px 16px',
              font: "600 12.5px/1.65 'Quicksand'",
              color: 'var(--ink-body)'
            }}
          >
            <ol style={{ margin: 0, paddingLeft: 18 }}>
              <li>Save the plugin, then in WordPress open Plugins → Add New → Upload Plugin and activate it.</li>
              <li>In WordPress, open Settings → Mr. AI Marketer and create a connection key.</li>
              <li>Paste the website address and the key below.</li>
            </ol>
            <button type="button" style={{ ...secondaryButtonSmall, marginTop: 10 }} onClick={() => void savePlugin()}>
              Save the WordPress plugin…
            </button>
            {pluginNote && <div style={hint}>{pluginNote}</div>}
          </div>
        )}

        <div style={row}>
          <Field id="site-name" name="Name" value={name} onChange={setName} placeholder="My blog" />
          <Field id="site-url" name="Website address" flex={1.4} value={url} onChange={setUrl} placeholder="https://example.com" />
        </div>

        {kind === 'html' && (
          <>
            <div>
              <label style={label} htmlFor="site-protocol">
                How to reach its files
              </label>
              <select
                id="site-protocol"
                value={html.protocol}
                onChange={(e) => {
                  set('protocol', e.target.value as HtmlProtocol)
                  setUseKey(false)
                }}
                style={select}
              >
                {PROTOCOLS.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
              {html.protocol === 'ftp' && (
                <div style={{ ...hint, color: 'var(--danger-ink)' }}>
                  Plain FTP sends your password unprotected. Use SFTP or FTPS if your host offers either.
                </div>
              )}
              {isGithub && (
                <div style={hint}>
                  For sites that GitHub Pages, Netlify, Cloudflare Pages or Vercel deploys from a repository.
                </div>
              )}
            </div>

            {isGithub ? (
              <div style={row}>
                <Field id="site-repo" name="Repository" flex={2} value={html.repo} onChange={(v) => set('repo', v)} placeholder="owner/name" />
                <Field id="site-branch" name="Branch" value={html.branch} onChange={(v) => set('branch', v)} />
              </div>
            ) : (
              <div style={row}>
                <Field id="site-host" name="Server" flex={2} value={html.host} onChange={(v) => set('host', v)} placeholder="ftp.example.com" />
                <Field
                  id="site-port"
                  name="Port"
                  flex={0.8}
                  type="number"
                  value={html.port ?? ''}
                  onChange={(v) => set('port', v ? Number(v) : null)}
                  placeholder={html.protocol === 'sftp' ? '22' : '21'}
                />
                <Field id="site-user" name="Username" flex={1.4} value={html.username} onChange={(v) => set('username', v)} />
              </div>
            )}
          </>
        )}

        <div>
          {useKey ? (
            <>
              <label style={label} htmlFor="site-secret">
                {secretName}
              </label>
              <textarea
                id="site-secret"
                rows={4}
                value={secret}
                onChange={(e) => setSecret(e.target.value)}
                style={textarea}
                placeholder={secretPlaceholder || '-----BEGIN OPENSSH PRIVATE KEY-----'}
              />
            </>
          ) : (
            <Field
              id="site-secret"
              name={secretName}
              type="password"
              value={secret}
              onChange={setSecret}
              placeholder={secretPlaceholder}
              note={
                kind === 'html' && isGithub
                  ? 'A fine-grained token limited to this repository, with “Contents: read and write”.'
                  : undefined
              }
            />
          )}
          {kind === 'html' && html.protocol === 'sftp' && (
            <button
              type="button"
              style={{ ...hint, border: 0, background: 'none', padding: 0, color: 'var(--accent-deep)', cursor: 'pointer' }}
              onClick={() => {
                setUseKey(!useKey)
                setSecret('')
              }}
            >
              {useKey ? 'Use a password instead' : 'Use a private key instead'}
            </button>
          )}
        </div>

        {kind === 'html' && (
          <>
            <div style={row}>
              <Field
                id="site-root"
                name="Website folder"
                value={html.root}
                onChange={(v) => set('root', v)}
                placeholder={isGithub ? 'e.g. docs or public' : 'e.g. public_html'}
                note="The folder your home page is in. Leave blank if it is the first folder you land in."
              />
              <Field
                id="site-blog"
                name="Blog folder"
                value={html.blogPath}
                onChange={(v) => set('blogPath', v)}
                note={`Posts go to ${html.blogPath ? `/${html.blogPath.replace(/^\/+|\/+$/g, '')}` : ''}/your-post.html`}
              />
            </div>

            <div>
              <button type="button" style={secondaryButtonSmall} onClick={() => setShowTemplate(!showTemplate)}>
                {showTemplate ? 'Hide page template' : 'Use my own page design…'}
              </button>
              {showTemplate && (
                <>
                  <textarea
                    aria-label="Page template"
                    rows={8}
                    value={html.template}
                    onChange={(e) => set('template', e.target.value)}
                    style={{ ...textarea, marginTop: 10, font: '500 12px/1.5 Consolas, monospace' }}
                    placeholder="Paste a full HTML page from your site here"
                  />
                  <div style={hint}>
                    Put {'{{title}}'} and {'{{content}}'} where they belong. You can also use {'{{date}}'},{' '}
                    {'{{description}}'}, {'{{cover}}'}, {'{{cover_url}}'}, {'{{tags}}'}, {'{{url}}'}, {'{{blog_url}}'} and{' '}
                    {'{{site_name}}'}. Leave this blank for a simple built-in design.
                  </div>
                </>
              )}
            </div>
          </>
        )}

        {error && (
          <div role="alert" style={{ font: "700 12.5px/1.5 'Quicksand'", color: 'var(--danger-ink)' }}>
            {error}
          </div>
        )}

        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          <button
            type="button"
            style={{ ...primaryButton, flex: 1, opacity: saving ? 0.6 : 1 }}
            disabled={saving}
            onClick={() => void save()}
          >
            {saving ? 'Saving…' : 'Save and verify'}
          </button>
          <button type="button" style={secondaryButtonSmall} disabled={saving} onClick={onClose}>
            Cancel
          </button>
        </div>
      </div>
    </div>
  )
}
