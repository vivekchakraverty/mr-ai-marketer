import { useCallback, useEffect, useState } from 'react'
import { blogPublisherApi, type BlogPost, type BlogSite } from '../api/blogPublisher'
import { siteCmsApi, type SiteChange, type SiteFile, type SiteFolder, type SitePost } from '../api/siteCms'
import { useAppStore } from '../state/store'
import { label, secondaryButtonSmall, select } from '../styles/styleKit'
import { ConfirmButton, PageLink, STATUS_LABEL, hint, link, message, problem, rowCard, when } from './blogShared'
import PictureButton from './PictureButton'
import SegmentedControl from './SegmentedControl'
import SitePageEditor, { type PageTarget } from './SitePageEditor'
import SitePostEditor from './SitePostEditor'

const TABS = ['Posts', 'Pages and pictures', 'Undo'] as const
type Tab = (typeof TABS)[number]

type Editing = { kind: 'post'; post: BlogPost | null } | { kind: 'page'; page: PageTarget }

const POLL_INTERVAL_MS = 15000
const title = { font: "700 14px 'Quicksand'", color: 'var(--ink)' } as const
const detail = { font: "600 12px 'Quicksand'", color: 'var(--ink-faint)' } as const
const row = { ...rowCard, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' } as const
const rows = { display: 'flex', flexDirection: 'column', gap: 8 } as const

/** A small CMS for the HTML sites connected under Blog sites. */
export default function SiteEditor(): React.JSX.Element {
  const target = useAppStore((s) => s.siteEditorTarget)
  const clearTarget = useAppStore((s) => s.clearSiteEditorTarget)
  const setView = useAppStore((s) => s.setDistributeView)

  const [sites, setSites] = useState<BlogSite[] | null>(null)
  const [siteId, setSiteId] = useState('')
  const [tab, setTab] = useState<Tab>('Posts')
  const [editing, setEditing] = useState<Editing | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    blogPublisherApi.sites().then(setSites, (err) => setError(message(err)))
  }, [])

  // Arriving from Blog sites, for a site or for one of its posts.
  useEffect(() => {
    if (!target) return
    clearTarget()
    setSiteId(target.siteId)
    setTab('Posts')
    if (!target.postId) return
    blogPublisherApi.post(target.postId).then(
      (post) => setEditing({ kind: 'post', post }),
      (err) => setError(message(err))
    )
  }, [target, clearTarget])

  const ready = (sites ?? []).filter((s) => s.kind === 'html' && s.verifiedAt && s.hasSecret)
  const site = ready.find((s) => s.id === siteId) ?? ready[0] ?? null

  if (error) {
    return (
      <div role="alert" style={problem}>
        {error}
      </div>
    )
  }
  if (!sites) return <div style={hint}>Loading…</div>
  if (!site) {
    return (
      <div style={{ ...rowCard, borderStyle: 'dashed', padding: 34, textAlign: 'center' }}>
        <div style={title}>Connect an HTML website and verify it first.</div>
        <div style={{ ...hint, marginBottom: 14 }}>
          This edits websites made of plain HTML files. WordPress sites have their own editor.
        </div>
        <button type="button" style={secondaryButtonSmall} onClick={() => setView('sites')}>
          Go to Blog sites
        </button>
      </div>
    )
  }

  if (editing?.kind === 'post') {
    return <SitePostEditor key={editing.post?.id ?? 'new'} site={site} post={editing.post} onClose={() => setEditing(null)} />
  }
  if (editing?.kind === 'page') {
    return <SitePageEditor site={site} target={editing.page} onClose={() => setEditing(null)} />
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div style={{ display: 'flex', gap: 16, alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <div style={{ flex: 1, minWidth: 220 }}>
          <label style={label} htmlFor="cms-site">
            Website
          </label>
          <select id="cms-site" value={site.id} onChange={(e) => setSiteId(e.target.value)} style={select}>
            {ready.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.url})
              </option>
            ))}
          </select>
        </div>
        <div style={{ flex: 1.4, minWidth: 340 }}>
          <SegmentedControl options={TABS} value={tab} onChange={(v) => setTab(v as Tab)} />
        </div>
      </div>

      {tab === 'Posts' && (
        <Posts
          key={site.id}
          site={site}
          onEdit={(post) => setEditing({ kind: 'post', post })}
          onEditPage={(path) => setEditing({ kind: 'page', page: { path } })}
        />
      )}
      {tab === 'Pages and pictures' && (
        <Files key={site.id} site={site} onOpen={(page) => setEditing({ kind: 'page', page })} />
      )}
      {tab === 'Undo' && <Changes key={site.id} site={site} />}
    </div>
  )
}

// --- Posts ------------------------------------------------------------------

function Posts({
  site,
  onEdit,
  onEditPage
}: {
  site: BlogSite
  onEdit: (post: BlogPost | null) => void
  onEditPage: (path: string) => void
}): React.JSX.Element {
  const [live, setLive] = useState<SitePost[] | null>(null)
  const [pending, setPending] = useState<BlogPost[]>([])
  const [confirming, setConfirming] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')

  // The app's own record is cheap and changes when the scheduler runs. The site is asked only
  // when that record says something went out, not every few seconds.
  const loadPending = useCallback(async (): Promise<string> => {
    const posts = (await blogPublisherApi.posts()).filter((p) => p.site_id === site.id)
    setPending(posts.filter((p) => p.status !== 'published' && p.status !== 'cancelled'))
    return posts
      .filter((p) => p.status === 'published')
      .map((p) => p.id)
      .join()
  }, [site.id])

  const refresh = useCallback(async (): Promise<string> => {
    const published = await loadPending()
    setLive(await siteCmsApi.posts(site.id))
    return published
  }, [site.id, loadPending])

  useEffect(() => {
    let gone = false
    let seen: string | null = null
    const look = async (): Promise<void> => {
      try {
        if (seen === null) seen = await refresh()
        else {
          const published = await loadPending()
          if (published !== seen && !gone) {
            setLive(await siteCmsApi.posts(site.id))
            seen = published
          }
        }
      } catch (err) {
        if (!gone) setError(message(err))
      }
    }
    void look()
    const interval = setInterval(() => void look(), POLL_INTERVAL_MS)
    return () => {
      gone = true
      clearInterval(interval)
    }
  }, [site.id, refresh, loadPending])

  async function act(work: () => Promise<string | void>): Promise<void> {
    setConfirming(null)
    setBusy(true)
    setError('')
    setNote('')
    try {
      setNote((await work()) || '')
      await refresh()
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  async function open(id: string): Promise<void> {
    try {
      onEdit(await blogPublisherApi.post(id))
    } catch (err) {
      setError(message(err))
    }
  }

  const livePages = new Set((live ?? []).map((p) => p.page_id))
  return (
    <div style={rows}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
        <div style={{ ...hint, marginTop: 0 }}>Deleting a post also takes it off the blog&rsquo;s front page. Undo can bring it back.</div>
        <button type="button" style={secondaryButtonSmall} onClick={() => onEdit(null)}>
          + New post
        </button>
      </div>
      {error && (
        <div role="alert" style={problem}>
          {error}
        </div>
      )}
      {note && <div style={hint}>{note}</div>}

      {pending.map((post) => (
        <div key={post.id} style={row}>
          <div style={{ flex: 1, minWidth: 220 }}>
            <div style={title}>{post.title}</div>
            <div style={detail}>
              {livePages.has(post.page_id) ? 'Change to a live post · ' : ''}
              {STATUS_LABEL[post.status]}
              {post.status === 'scheduled' && post.scheduled_at ? ` for ${when(post.scheduled_at)}` : ''}
            </div>
            {post.error && <div style={{ ...problem, marginTop: 4 }}>{post.error}</div>}
          </div>
          {post.status !== 'publishing' && (
            <button type="button" style={secondaryButtonSmall} disabled={busy} onClick={() => void open(post.id)}>
              Edit
            </button>
          )}
          {post.status === 'scheduled' && (
            <ConfirmButton
              label="Cancel"
              confirmLabel="Cancel this post"
              open={confirming === post.id}
              busy={busy}
              onOpen={(isOpen) => setConfirming(isOpen ? post.id : null)}
              onConfirm={() => void act(async () => void (await blogPublisherApi.cancelPost(post.id)))}
            />
          )}
        </div>
      ))}

      {!live && !error && <div style={hint}>Reading the site…</div>}
      {live?.length === 0 && pending.length === 0 && <div style={hint}>No posts on this site yet.</div>}
      {(live ?? []).map((post) => {
        const change = pending.find((p) => p.page_id === post.page_id && p.status === 'scheduled')
        return (
          <div key={post.page_id} style={row}>
            <div style={{ flex: 1, minWidth: 220 }}>
              <div style={title}>{post.title}</div>
              <div style={detail}>
                Published · {when(post.date)}
                {change?.scheduled_at ? ` · changes ${when(change.scheduled_at)}` : ''}
              </div>
            </div>
            <PageLink url={post.url} />
            {!change &&
              (post.post_id ? (
                <button
                  type="button"
                  style={secondaryButtonSmall}
                  disabled={busy}
                  onClick={() => post.post_id && void open(post.post_id)}
                >
                  Edit
                </button>
              ) : (
                <button
                  type="button"
                  style={secondaryButtonSmall}
                  title="Published from another computer, so only its finished page can be edited here"
                  onClick={() => onEditPage(post.path)}
                >
                  Edit page
                </button>
              ))}
            {!change && (
              <ConfirmButton
                label="Delete"
                confirmLabel="Delete from site"
                open={confirming === post.page_id}
                busy={busy}
                onOpen={(isOpen) => setConfirming(isOpen ? post.page_id : null)}
                onConfirm={() => void act(() => siteCmsApi.deletePost(site.id, post.page_id))}
              />
            )}
          </div>
        )
      })}
    </div>
  )
}

// --- Pages and pictures -------------------------------------------------------

const size = (bytes: number | null): string =>
  bytes === null ? '' : bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`

function Files({ site, onOpen }: { site: BlogSite; onOpen: (page: PageTarget) => void }): React.JSX.Element {
  const folder = useAppStore((s) => s.siteEditorFolder[site.id] ?? '')
  const setFolder = useAppStore((s) => s.setSiteEditorFolder)
  const [found, setFound] = useState<SiteFolder | null>(null)
  const [error, setError] = useState('')
  const [confirming, setConfirming] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async (): Promise<void> => {
    try {
      setFound(await siteCmsApi.files(site.id, folder))
      setError('')
    } catch (err) {
      setError(message(err))
    }
  }, [site.id, folder])

  useEffect(() => {
    setFound(null)
    void load()
  }, [load])

  async function removeImage(image: SiteFile): Promise<void> {
    setConfirming(null)
    setBusy(true)
    try {
      await siteCmsApi.deleteImage(site.id, image.path)
      await load()
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  const crumbs = folder ? folder.split('/') : []
  return (
    <div style={rows}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div style={{ ...detail, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <button type="button" style={link} onClick={() => setFolder(site.id, '')}>
            {site.name}
          </button>
          {crumbs.map((name, i) => (
            <span key={crumbs.slice(0, i + 1).join('/')}>
              /{' '}
              <button type="button" style={link} onClick={() => setFolder(site.id, crumbs.slice(0, i + 1).join('/'))}>
                {name}
              </button>
            </span>
          ))}
        </div>
        <div style={{ display: 'flex', gap: 10 }}>
          <PictureButton
            style={secondaryButtonSmall}
            onPick={async (file) => {
              try {
                await siteCmsApi.addSiteImage(site.id, folder, file)
                await load()
              } catch (err) {
                setError(message(err))
              }
            }}
          >
            + Upload a picture here
          </PictureButton>
          <button type="button" style={secondaryButtonSmall} onClick={() => onOpen({ path: null, folder })}>
            + New page
          </button>
        </div>
      </div>
      {error && (
        <div role="alert" style={problem}>
          {error}
        </div>
      )}
      {!found && !error && <div style={hint}>Reading the site…</div>}
      {found && found.folders.length + found.pages.length + found.images.length === 0 && (
        <div style={hint}>No pages or pictures in this folder.</div>
      )}

      {found?.folders.map((f) => (
        <button
          key={f.path}
          type="button"
          style={{ ...row, cursor: 'pointer', textAlign: 'left' }}
          onClick={() => setFolder(site.id, f.path)}
        >
          <span style={title}>📁 {f.name}</span>
        </button>
      ))}
      {found?.pages.map((page) => (
        <div key={page.path} style={row}>
          <div style={{ flex: 1, minWidth: 220 }}>
            <div style={title}>{page.name}</div>
            <div style={detail}>{[size(page.size), page.modified && when(page.modified)].filter(Boolean).join(' · ')}</div>
          </div>
          <PageLink url={page.url} />
          <button type="button" style={secondaryButtonSmall} onClick={() => onOpen({ path: page.path })}>
            Edit
          </button>
        </div>
      ))}

      {found && found.images.length > 0 && (
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', marginTop: 8 }}>
          {found.images.map((image) => (
            <div key={image.path} style={{ width: 170 }}>
              <img
                src={image.url}
                alt={image.name}
                loading="lazy"
                style={{ width: 170, height: 106, objectFit: 'cover', borderRadius: 10, border: '2px solid var(--border)' }}
              />
              <div style={{ ...detail, overflowWrap: 'anywhere' }}>
                {image.name} {image.size !== null && `· ${size(image.size)}`}
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 4 }}>
                <ConfirmButton
                  label="Delete"
                  confirmLabel="Delete"
                  question="Pages that use it will show a gap."
                  open={confirming === image.path}
                  busy={busy}
                  onOpen={(isOpen) => setConfirming(isOpen ? image.path : null)}
                  onConfirm={() => void removeImage(image)}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

// --- Undo -------------------------------------------------------------------

function Changes({ site }: { site: BlogSite }): React.JSX.Element {
  const [changes, setChanges] = useState<SiteChange[] | null>(null)
  const [confirming, setConfirming] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')

  const load = useCallback(async (): Promise<void> => {
    try {
      setChanges(await siteCmsApi.history(site.id))
    } catch (err) {
      setError(message(err))
    }
  }, [site.id])

  useEffect(() => void load(), [load])

  async function restore(change: SiteChange): Promise<void> {
    setConfirming(null)
    setBusy(true)
    setError('')
    setNote('')
    try {
      const notice = await siteCmsApi.restore(site.id, change.id)
      setNote(['The earlier files are back on the site.', notice].filter(Boolean).join(' '))
      await load()
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div style={rows}>
      <div style={{ ...hint, marginTop: 0 }}>
        Before changing or deleting a file, the app keeps a copy of it on this computer. Undoing a change puts those copies
        back; what is there now is kept too, so you can undo that as well.
      </div>
      {error && (
        <div role="alert" style={problem}>
          {error}
        </div>
      )}
      {note && (
        <div role="status" style={title}>
          {note}
        </div>
      )}
      {changes?.length === 0 && <div style={hint}>Nothing has been replaced on this site yet.</div>}
      {(changes ?? []).map((change) => (
        <div key={change.id} style={row}>
          <div style={{ flex: 1, minWidth: 220 }}>
            <div style={title}>{change.label}</div>
            <div style={detail}>
              {when(change.created_at)} · {change.files.length === 1 ? change.files[0] : `${change.files.length} files`}
            </div>
          </div>
          <ConfirmButton
            label="Undo this"
            confirmLabel="Put the earlier files back"
            open={confirming === change.id}
            busy={busy}
            onOpen={(isOpen) => setConfirming(isOpen ? change.id : null)}
            onConfirm={() => void restore(change)}
          />
        </div>
      ))}
    </div>
  )
}
