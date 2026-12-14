import { useState } from 'react'
import {
  buildWebsite,
  fetchOutputBytes,
  reviseWebsite,
  type WebsiteBuild,
  type WebsiteSource,
  type WebsiteStack
} from '../api/client'
import BackendImage from '../components/BackendImage'
import SegmentedControl from '../components/SegmentedControl'
import { refreshLibrary } from '../state/actions'
import { useAppStore } from '../state/store'
import { codeBlock, label, paperCard, pill, primaryButton, primaryButtonSmall, secondaryButtonSmall, textInput, textarea } from '../styles/styleKit'

const SOURCES: { key: WebsiteSource; label: string }[] = [
  { key: 'html', label: 'HTML mockup' },
  { key: 'claude', label: 'Claude Design' },
  { key: 'figma', label: 'Figma' }
]
const STACKS: { key: WebsiteStack; label: string }[] = [
  { key: 'html', label: 'HTML + CSS' },
  { key: 'tailwind', label: 'Tailwind' }
]
const DEVICES = { Desktop: '100%', Tablet: '820px', Mobile: '390px' } as const
type Device = keyof typeof DEVICES
type View = 'Preview' | 'Design' | 'Code'

const SOURCE_HELP: Record<WebsiteSource, string> = {
  html: 'Upload an .html file, or a .zip with its CSS, images and fonts. A public link to a mockup works too.',
  claude:
    'In Claude Design, use Export → HTML (or .zip) and upload it. A share link works only if the design is public.',
  figma: 'Paste a Figma link (Share → Copy link). Select a frame first to build just that frame. Needs a Figma token in Settings.'
}

export default function WebsiteBuilder(): React.JSX.Element {
  const requireHf = useAppStore((s) => s.requireHf)
  const goCreate = useAppStore((s) => s.goCreate)
  const goSettings = useAppStore((s) => s.goSettings)

  const [source, setSource] = useState<WebsiteSource>('html')
  const [file, setFile] = useState<File | null>(null)
  const [url, setUrl] = useState('')
  const [stack, setStack] = useState<WebsiteStack>('html')
  const [instructions, setInstructions] = useState('')
  const [result, setResult] = useState<WebsiteBuild | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [view, setView] = useState<View>('Preview')
  const [device, setDevice] = useState<Device>('Desktop')
  const [openFile, setOpenFile] = useState('index.html')
  const [revision, setRevision] = useState('')
  const [revising, setRevising] = useState(false)
  const [saved, setSaved] = useState('')

  async function handleBuild(): Promise<void> {
    if (!requireHf()) return
    if (source === 'figma' && !url.trim()) return setError('Paste the Figma link.')
    if (source !== 'figma' && !file && !url.trim()) return setError('Upload the mockup or paste its link.')
    if (source === 'figma') {
      const settings = await window.api.settings.getAll()
      if (!settings.figmaToken) return setError('Add your Figma personal access token in Settings first.')
    }
    setLoading(true)
    setError('')
    setSaved('')
    try {
      const res = await buildWebsite({ source, file: source === 'figma' ? null : file, url, stack, instructions })
      setResult(res)
      setView('Preview')
      setOpenFile('index.html')
      void refreshLibrary()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  async function handleRevise(): Promise<void> {
    if (!result || !revision.trim()) return
    setRevising(true)
    setError('')
    try {
      const res = await reviseWebsite(result.runId, revision)
      setResult(res)
      setRevision('')
      void refreshLibrary()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setRevising(false)
    }
  }

  async function handleSaveZip(): Promise<void> {
    if (!result) return
    try {
      const bytes = await fetchOutputBytes(result.zipUrl)
      const name = `${result.title.replace(/[\\/:*?"<>|]/g, '-').trim() || 'website'}.zip`
      if (await window.api.saveBytes(name, bytes)) setSaved('Saved.')
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }

  const current = result?.files.find((f) => f.name === openFile) ?? result?.files[0]

  return (
    <div style={{ maxWidth: 1320, margin: '0 auto', padding: '22px 34px 60px' }}>
      <div style={{ font: "700 13px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer', marginBottom: 14 }} onClick={goCreate}>
        ← Create
      </div>
      <div style={{ display: 'flex', gap: 24, alignItems: 'flex-start' }}>
        <div
          style={{
            width: 340,
            flexShrink: 0,
            background: 'var(--surface-tint)',
            border: '2.5px solid var(--border)',
            borderRadius: 22,
            padding: 24,
            boxShadow: 'var(--shadow-md)',
            display: 'flex',
            flexDirection: 'column',
            gap: 16
          }}
        >
          <div>
            <div style={{ font: "700 22px 'Kalam'", color: 'var(--ink)' }}>Website Builder</div>
            <div style={{ font: "600 12.5px 'Quicksand'", color: 'var(--ink-muted)', marginTop: 2 }}>
              From a design to clean, responsive code.
            </div>
          </div>

          <div>
            <label style={label}>Design from</label>
            <SegmentedControl
              options={SOURCES.map((s) => s.label)}
              value={SOURCES.find((s) => s.key === source)!.label}
              onChange={(v) => {
                setSource(SOURCES.find((s) => s.label === v)!.key)
                setError('')
              }}
            />
            <div style={{ font: "600 11.5px/1.45 'Quicksand'", color: 'var(--ink-muted)', marginTop: 6 }}>{SOURCE_HELP[source]}</div>
          </div>

          {source !== 'figma' && (
            <div>
              <label style={label}>Mockup file</label>
              <input
                type="file"
                accept=".html,.htm,.zip,text/html,application/zip"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                style={{ font: "600 12.5px 'Quicksand'", color: 'var(--ink-body)' }}
              />
            </div>
          )}
          <div>
            <label style={label}>{source === 'figma' ? 'Figma link' : file ? 'Or a link (ignored while a file is chosen)' : 'Or a link'}</label>
            <input
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder={source === 'figma' ? 'https://www.figma.com/design/…?node-id=…' : 'https://…'}
              style={textInput}
            />
            {source === 'figma' && (
              <div style={{ font: "600 11.5px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer', marginTop: 5 }} onClick={goSettings}>
                Figma token → Settings
              </div>
            )}
          </div>

          <div>
            <label style={label}>Code style</label>
            <SegmentedControl
              options={STACKS.map((s) => s.label)}
              value={STACKS.find((s) => s.key === stack)!.label}
              onChange={(v) => setStack(STACKS.find((s) => s.label === v)!.key)}
            />
          </div>
          <div>
            <label style={label}>Notes for the build</label>
            <textarea
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
              placeholder="Optional — e.g. sticky header, our brand font is Poppins, the CTA goes to /signup"
              rows={3}
              style={textarea}
            />
          </div>

          <div style={{ ...primaryButton, opacity: loading ? 0.6 : 1 }} onClick={loading ? undefined : handleBuild}>
            {loading ? 'Building…' : 'Build website'}
          </div>
          {loading && (
            <div style={{ font: "600 12px/1.5 'Quicksand'", color: 'var(--ink-muted)' }}>
              Reading the design and writing the code — usually one to three minutes.
            </div>
          )}
          {error && <div style={{ font: "700 12.5px/1.45 'Quicksand'", color: '#a34a3a' }}>{error}</div>}
        </div>

        <div style={{ flex: 1, minWidth: 0 }}>
          {result && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  <span style={{ font: "700 18px 'Kalam'", color: 'var(--ink)' }}>{result.title}</span>
                  <span style={pill}>{result.stack === 'tailwind' ? 'Tailwind' : 'HTML + CSS'}</span>
                  <span style={pill}>{result.files.length + result.assets.length} files</span>
                </div>
                <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                  {saved && <span style={{ font: "600 12px 'Quicksand'", color: 'var(--ink-muted)' }}>{saved}</span>}
                  <div style={secondaryButtonSmall} onClick={() => void window.api.openFile(result.sitePath)}>
                    Open folder
                  </div>
                  <div style={primaryButtonSmall} onClick={() => void handleSaveZip()}>
                    Save .zip
                  </div>
                </div>
              </div>

              <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                <SegmentedControl options={['Preview', 'Design', 'Code']} value={view} onChange={(v) => setView(v as View)} />
                {view === 'Preview' && (
                  <SegmentedControl options={Object.keys(DEVICES)} value={device} onChange={(v) => setDevice(v as Device)} />
                )}
              </div>

              <div style={{ ...paperCard, padding: 14 }}>
                {view === 'Preview' && (
                  <div style={{ display: 'flex', justifyContent: 'center', background: 'var(--surface-tint)', borderRadius: 12, padding: device === 'Desktop' ? 0 : 14 }}>
                    <iframe
                      key={result.runId + result.previewHtml.length}
                      title="Website preview"
                      srcDoc={result.previewHtml}
                      // Scripts may run (menus, carousels) but the page gets no origin: it can't
                      // reach the app, its storage or the backend.
                      sandbox="allow-scripts"
                      style={{
                        width: DEVICES[device],
                        maxWidth: '100%',
                        height: 720,
                        border: '2px solid var(--border-paper)',
                        borderRadius: 10,
                        background: '#fff'
                      }}
                    />
                  </div>
                )}
                {view === 'Design' &&
                  (result.designImages.length ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 12, maxHeight: 760, overflowY: 'auto' }}>
                      {result.designImages.map((img, i) => (
                        <BackendImage key={img} url={img} alt={`Design ${i + 1}`} style={{ width: '100%', borderRadius: 10, border: '2px solid var(--border-paper)' }} />
                      ))}
                    </div>
                  ) : (
                    <div style={{ font: "600 13px 'Quicksand'", color: 'var(--ink-muted)', padding: 20 }}>
                      No screenshot of the design was available; it was built from the markup.
                    </div>
                  ))}
                {view === 'Code' && current && (
                  <div>
                    <div style={{ display: 'flex', gap: 8, marginBottom: 10, flexWrap: 'wrap' }}>
                      {result.files.map((f) => (
                        <div
                          key={f.name}
                          style={{ ...pill, cursor: 'pointer', opacity: f.name === current.name ? 1 : 0.55 }}
                          onClick={() => setOpenFile(f.name)}
                        >
                          {f.name}
                        </div>
                      ))}
                      <div
                        style={{ ...pill, cursor: 'pointer', marginLeft: 'auto' }}
                        onClick={() => void navigator.clipboard.writeText(current.content)}
                      >
                        Copy
                      </div>
                    </div>
                    <pre style={{ ...codeBlock, maxHeight: 680, overflow: 'auto', whiteSpace: 'pre', margin: 0 }}>{current.content}</pre>
                    {result.assets.length > 0 && (
                      <div style={{ font: "600 12px/1.5 'Quicksand'", color: 'var(--ink-faint)', marginTop: 8 }}>
                        Assets: {result.assets.join(', ')}
                      </div>
                    )}
                  </div>
                )}
              </div>

              <div style={{ display: 'flex', gap: 10 }}>
                <input
                  value={revision}
                  onChange={(e) => setRevision(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && !revising && void handleRevise()}
                  placeholder="Ask for a change — e.g. make the hero image full-bleed on mobile"
                  style={{ ...textInput, flex: 1 }}
                />
                <div
                  style={{ ...primaryButtonSmall, opacity: revising || !revision.trim() ? 0.6 : 1 }}
                  onClick={revising ? undefined : () => void handleRevise()}
                >
                  {revising ? 'Revising…' : 'Revise'}
                </div>
              </div>

              <div style={{ font: "600 12px/1.55 'Quicksand'", color: 'var(--ink-faint)' }}>
                Built by {result.model}.
                {result.notes.map((n) => (
                  <div key={n}>{n}</div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
