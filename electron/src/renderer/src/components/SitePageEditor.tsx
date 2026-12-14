import { useEffect, useState } from 'react'
import type { BlogSite } from '../api/blogPublisher'
import { siteCmsApi, type PageEdits, type PageOutline, type SiteFile } from '../api/siteCms'
import { card, label, primaryButton, secondaryButtonSmall, select, textInput, textarea } from '../styles/styleKit'
import { ConfirmButton, PageLink, PagePreview, heading, hint, message, problem } from './blogShared'
import PictureButton from './PictureButton'
import SegmentedControl from './SegmentedControl'

/** A page on the site, or a new one to be made in `folder`. */
export type PageTarget = { path: string } | { path: null; folder: string }

const MODES = ['Text', 'HTML', 'Preview'] as const
type Mode = (typeof MODES)[number]

const TAG_NAMES: Record<string, string> = {
  h1: 'Main heading',
  h2: 'Heading',
  h3: 'Subheading',
  li: 'List item',
  td: 'Table cell',
  th: 'Table heading',
  blockquote: 'Quote',
  button: 'Button',
  figcaption: 'Caption',
  footer: 'Footer',
  nav: 'Menu'
}

interface Props {
  site: BlogSite
  target: PageTarget
  onClose: () => void
}

/** Edits one page. The words can be changed without touching the design; the HTML is there for
 * everything else. Both work on the same source, which is only sent to the site by Save. */
export default function SitePageEditor({ site, target, onClose }: Props): React.JSX.Element {
  const [path, setPath] = useState(target.path)
  const [newPath, setNewPath] = useState(target.path === null && target.folder ? `${target.folder}/` : '')
  const [version, setVersion] = useState<string | null>(null)
  const [url, setUrl] = useState('')
  const [isPost, setIsPost] = useState(false)
  const [page, setPage] = useState<PageOutline | null>(null)
  /** Typed under Text and not yet worked into `page.html`. */
  const [edits, setEdits] = useState<PageEdits>({})
  const [mode, setMode] = useState<Mode>('Text')
  const [copies, setCopies] = useState<SiteFile[]>([])
  const [copied, setCopied] = useState('')
  const [dirty, setDirty] = useState(false)
  const [confirming, setConfirming] = useState<'leave' | 'delete' | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState('')

  useEffect(() => {
    let gone = false
    const open = async (): Promise<void> => {
      let html: string
      if (target.path !== null) {
        const found = await siteCmsApi.page(site.id, target.path)
        if (gone) return
        html = found.html
        setVersion(found.version)
        setUrl(found.url)
        setIsPost(Boolean(found.page_id))
      } else {
        html = await siteCmsApi.starter(site.id)
        const here = await siteCmsApi.files(site.id, target.folder)
        if (!gone) setCopies(here.pages)
      }
      const outline = await siteCmsApi.edit(html)
      if (!gone) setPage(outline)
    }
    open().catch((err) => !gone && setError(message(err)))
    return () => {
      gone = true
    }
  }, [site.id, target])

  function change(next: (current: PageEdits) => PageEdits): void {
    setEdits(next)
    setDirty(true)
    setDone('')
  }

  /** Work what was typed under Text into the source, and return that source. */
  async function settle(): Promise<PageOutline | null> {
    if (!page) return null
    const next = await siteCmsApi.edit(page.html, edits)
    setPage(next)
    setEdits({})
    return next
  }

  async function run(work: () => Promise<void>): Promise<void> {
    setBusy(true)
    setError('')
    try {
      await work()
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  function copyFrom(from: string): void {
    void run(async () => {
      const html = from ? (await siteCmsApi.page(site.id, from)).html : await siteCmsApi.starter(site.id)
      setCopied(from)
      setEdits({})
      setPage(await siteCmsApi.edit(html))
    })
  }

  function save(): void {
    const where = path ?? newPath.trim().replace(/^\/+/, '')
    if (!where || where.endsWith('/')) {
      setError('Enter a page address, for example about.html.')
      return
    }
    const full = path || /\.html?$/i.test(where) ? where : `${where}.html`
    void run(async () => {
      const next = await settle()
      if (!next) return
      const result = await siteCmsApi.savePage(site.id, { path: full, html: next.html, version: version ?? undefined })
      setPath(result.path)
      setVersion(result.version)
      setUrl(result.url)
      setDirty(false)
      setDone(`Saved. ${result.notice}`)
    })
  }

  function remove(): void {
    setConfirming(null)
    void run(async () => {
      if (!path || !version) return
      await siteCmsApi.deletePage(site.id, path, version)
      onClose()
    })
  }

  // A new page is previewed as if it were already in its folder.
  const base = url || `${site.url}/${newPath.includes('/') ? newPath.slice(0, newPath.lastIndexOf('/') + 1) : ''}`

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 12, flexWrap: 'wrap' }}>
        {dirty ? (
          <ConfirmButton
            label="← Back"
            confirmLabel="Leave without saving"
            question="Your changes have not been saved."
            open={confirming === 'leave'}
            busy={busy}
            onOpen={(open) => setConfirming(open ? 'leave' : null)}
            onConfirm={onClose}
          />
        ) : (
          <button type="button" style={secondaryButtonSmall} disabled={busy} onClick={onClose}>
            ← Back
          </button>
        )}
        <div style={{ ...heading, flex: 1 }}>{path ?? 'New page'}</div>
        {path && url && <PageLink url={url} />}
        {path && version && !isPost && (
          <ConfirmButton
            label="Delete"
            confirmLabel="Delete from site"
            open={confirming === 'delete'}
            busy={busy}
            onOpen={(open) => setConfirming(open ? 'delete' : null)}
            onConfirm={remove}
          />
        )}
      </div>

      <div style={{ ...card, display: 'flex', flexDirection: 'column', gap: 16 }}>
        {isPost && (
          <div style={hint}>
            This page is a blog post. If you edit it under Posts later, that replaces what you change here.
          </div>
        )}
        {path === null && (
          <div style={{ display: 'flex', gap: 12 }}>
            <div style={{ flex: 1 }}>
              <label style={label} htmlFor="page-path">
                Page address
              </label>
              <input
                id="page-path"
                value={newPath}
                onChange={(e) => {
                  setNewPath(e.target.value)
                  setDirty(true)
                }}
                style={textInput}
                placeholder="about.html"
              />
            </div>
            <div style={{ flex: 1 }}>
              <label style={label} htmlFor="page-copy">
                Start from
              </label>
              <select id="page-copy" value={copied} disabled={busy} onChange={(e) => copyFrom(e.target.value)} style={select}>
                <option value="">A simple blank page</option>
                {copies.map((c) => (
                  <option key={c.path} value={c.path}>
                    A copy of {c.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        {!page && !error && <div style={hint}>Opening the page…</div>}
        {page && (
          <>
            <div style={{ maxWidth: 320 }}>
              <SegmentedControl
                options={MODES}
                value={mode}
                onChange={(next) => void run(async () => void ((await settle()) && setMode(next as Mode)))}
              />
            </div>
            {mode === 'Text' && <TextFields site={site} page={page} edits={edits} onChange={change} onError={setError} />}
            {mode === 'HTML' && (
              <textarea
                aria-label="Page HTML"
                rows={26}
                spellCheck={false}
                value={page.html}
                onChange={(e) => {
                  setPage({ ...page, html: e.target.value })
                  setDirty(true)
                  setDone('')
                }}
                style={{ ...textarea, resize: 'vertical', font: '500 12.5px/1.55 Consolas, monospace' }}
              />
            )}
            {mode === 'Preview' && (
              <>
                <PagePreview html={page.html} base={base} title="Page preview" />
                <div style={{ ...hint, marginTop: 0 }}>
                  Scripts are off in this preview, so menus, sliders and similar parts may look different.
                </div>
              </>
            )}
          </>
        )}

        {error && (
          <div role="alert" style={problem}>
            {error}
          </div>
        )}
        {page && (
          <button type="button" style={{ ...primaryButton, opacity: busy ? 0.6 : 1 }} disabled={busy} onClick={save}>
            {busy ? 'Working…' : path ? 'Save to the site' : 'Create the page'}
          </button>
        )}
        {done && (
          <div role="status" style={{ font: "700 13px 'Quicksand'", color: 'var(--ink)' }}>
            {done}
          </div>
        )}
      </div>
    </div>
  )
}

function TextFields({
  site,
  page,
  edits,
  onChange,
  onError
}: {
  site: BlogSite
  page: PageOutline
  edits: PageEdits
  onChange: (change: (current: PageEdits) => PageEdits) => void
  onError: (text: string) => void
}): React.JSX.Element {
  const details = [
    { key: 'title', name: 'Page title', note: 'Shown in the browser tab and in search results.' },
    { key: 'description', name: 'Description', note: 'A sentence or two that search engines may show.' },
    { key: 'image', name: 'Sharing picture', note: 'The full address of the picture shown when the page is shared.' }
  ] as const

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {details.map(({ key, name, note }) => (
        <div key={key}>
          <label style={label} htmlFor={`page-${key}`}>
            {name}
          </label>
          <input
            id={`page-${key}`}
            value={edits[key] ?? page[key]}
            onChange={(e) => onChange((current) => ({ ...current, [key]: e.target.value }))}
            style={textInput}
          />
          <div style={hint}>{note}</div>
        </div>
      ))}

      <div style={{ ...heading, fontSize: 16 }}>Text on the page</div>
      {page.texts.length === 0 && (
        <div style={{ ...hint, marginTop: 0 }}>No separate pieces of text were found. Use the HTML tab for this page.</div>
      )}
      {page.texts.map((block, i) => {
        const value = edits.texts?.[i] ?? block.text
        return (
          <div key={i}>
            <label style={label} htmlFor={`page-text-${i}`}>
              {TAG_NAMES[block.tag] ?? 'Text'}
              {block.rich ? ' (contains links or styling; keep the parts in <…>)' : ''}
            </label>
            <textarea
              id={`page-text-${i}`}
              rows={Math.min(8, Math.max(1, Math.ceil(value.length / 95)))}
              value={value}
              onChange={(e) =>
                onChange((current) => ({ ...current, texts: { ...current.texts, [i]: e.target.value } }))
              }
              style={{ ...textarea, resize: 'vertical' }}
            />
          </div>
        )
      })}

      {page.images.length > 0 && <div style={{ ...heading, fontSize: 16 }}>Pictures on the page</div>}
      {page.images.map((image, i) => {
        const set = (values: { src?: string; alt?: string }): void =>
          onChange((current) => ({
            ...current,
            images: { ...current.images, [i]: { ...current.images?.[i], ...values } }
          }))
        return (
          <div key={i} style={{ display: 'flex', gap: 10, alignItems: 'flex-end' }}>
            <div style={{ flex: 1.2 }}>
              <label style={label} htmlFor={`page-image-${i}`}>
                Address
              </label>
              <input
                id={`page-image-${i}`}
                value={edits.images?.[i]?.src ?? image.src}
                onChange={(e) => set({ src: e.target.value })}
                style={textInput}
              />
            </div>
            <div style={{ flex: 1 }}>
              <label style={label} htmlFor={`page-alt-${i}`}>
                Description
              </label>
              <input
                id={`page-alt-${i}`}
                value={edits.images?.[i]?.alt ?? image.alt}
                onChange={(e) => set({ alt: e.target.value })}
                style={textInput}
              />
            </div>
            <PictureButton
              style={secondaryButtonSmall}
              onPick={async (file) => {
                try {
                  const added = await siteCmsApi.addSiteImage(site.id, 'images', file)
                  set({ src: added.url })
                } catch (err) {
                  onError(message(err))
                }
              }}
            >
              Replace…
            </PictureButton>
          </div>
        )
      })}
    </div>
  )
}
