import { useCallback, useEffect, useRef, useState } from 'react'
import { blogPublisherApi, type BlogPost, type BlogSite } from '../api/blogPublisher'
import { useAppStore } from '../state/store'
import { card, label, primaryButton, secondaryButtonSmall, select, tag, textInput, textarea } from '../styles/styleKit'
import BackendImage from './BackendImage'
import BlogSiteModal from './BlogSiteModal'
import MarkdownPanel from './MarkdownPanel'

const POLL_INTERVAL_MS = 15000

/** Library entries that are articles. The rest are posts, plans and pictures. */
export const ARTICLE_TOOLS: readonly string[] = ['Blog', 'Guest', 'Tutorial', 'Docs']

const STATUS_LABEL: Record<BlogPost['status'], string> = {
  scheduled: 'Scheduled',
  scheduled_remote: 'Scheduled in WordPress',
  publishing: 'Publishing…',
  published: 'Published',
  failed: 'Failed',
  cancelled: 'Cancelled'
}

interface Draft {
  title: string
  slug: string
  markdown: string
  excerpt: string
  coverUrl: string
  coverAlt: string
  categories: string
  tags: string
  libraryItemId: string
  /** Pictures made with the article, offered as a cover or to put in the text. */
  images: string[]
}

const EMPTY_DRAFT: Draft = {
  title: '',
  slug: '',
  markdown: '',
  excerpt: '',
  coverUrl: '',
  coverAlt: '',
  categories: '',
  tags: '',
  libraryItemId: '',
  images: []
}

const hint = { font: "600 12px/1.55 'Quicksand'", color: 'var(--ink-faint)', marginTop: 5 } as const
const heading = { font: "700 18px 'Kalam'", color: 'var(--ink)' } as const
const problem = { font: "700 12.5px/1.5 'Quicksand'", color: 'var(--danger-ink)' } as const
const danger = { ...secondaryButtonSmall, color: 'var(--danger-ink)' } as const
const link = {
  border: 0,
  background: 'none',
  padding: 0,
  font: "700 12px 'Quicksand'",
  color: 'var(--accent-deep)',
  cursor: 'pointer'
} as const

const message = (err: unknown): string => (err instanceof Error ? err.message : String(err))
const list = (text: string): string[] =>
  text
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean)
const when = (iso: string): string => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export default function BlogSites(): React.JSX.Element {
  const library = useAppStore((s) => s.library)
  const draftItemId = useAppStore((s) => s.blogDraftItemId)
  const clearDraftItem = useAppStore((s) => s.clearBlogDraftItem)

  const [sites, setSites] = useState<BlogSite[] | null>(null)
  const [posts, setPosts] = useState<BlogPost[]>([])
  const [loadError, setLoadError] = useState('')
  const [editing, setEditing] = useState<BlogSite | 'new' | null>(null)
  const [verifying, setVerifying] = useState<string | null>(null)
  // What the last check or removal of a site had to say, shown on that site's own card.
  const [siteNotes, setSiteNotes] = useState<Record<string, string>>({})
  // The site or post asking "are you sure?". In the page, not window.confirm: see the note
  // in Distribute about what a native dialog does to Electron's date picker.
  const [confirming, setConfirming] = useState<string | null>(null)

  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT)
  const [siteId, setSiteId] = useState('')
  const [schedule, setSchedule] = useState(false)
  const [scheduledAt, setScheduledAt] = useState('')
  const [preview, setPreview] = useState(false)
  const [busy, setBusy] = useState(false)
  const [composeError, setComposeError] = useState('')
  const [result, setResult] = useState<BlogPost | null>(null)
  const [actingOn, setActingOn] = useState<string | null>(null)
  const [postErrors, setPostErrors] = useState<Record<string, string>>({})
  const composer = useRef<HTMLElement>(null)

  const refresh = useCallback(async (): Promise<void> => {
    try {
      const [nextSites, nextPosts] = await Promise.all([blogPublisherApi.sites(), blogPublisherApi.posts()])
      setSites(nextSites)
      setPosts(nextPosts)
      setLoadError('')
    } catch (err) {
      setLoadError(message(err))
    }
  }, [])

  useEffect(() => {
    void refresh()
    const interval = setInterval(() => void refresh(), POLL_INTERVAL_MS)
    return () => clearInterval(interval)
  }, [refresh])

  const loadFromLibrary = useCallback(async (id: string): Promise<void> => {
    setComposeError('')
    setResult(null)
    try {
      const item = await blogPublisherApi.fromLibrary(id)
      setDraft({
        ...EMPTY_DRAFT,
        title: item.title,
        markdown: item.markdown,
        images: item.images,
        coverUrl: item.images[0] ?? '',
        libraryItemId: item.id
      })
    } catch (err) {
      setComposeError(message(err))
    }
  }, [])

  // Arriving from the Blog Writer or the Library with an article in hand.
  useEffect(() => {
    if (!draftItemId) return
    clearDraftItem()
    void loadFromLibrary(draftItemId)
  }, [draftItemId, clearDraftItem, loadFromLibrary])

  const ready = (sites ?? []).filter((s) => s.verifiedAt)
  const site = ready.find((s) => s.id === siteId) ?? ready[0] ?? null
  const articles = library.filter((i) => ARTICLE_TOOLS.includes(i.tool))

  function set<K extends keyof Draft>(field: K, value: Draft[K]): void {
    setDraft((current) => ({ ...current, [field]: value }))
  }

  function noteSite(id: string, text: string): void {
    setSiteNotes((current) => ({ ...current, [id]: text }))
  }

  async function verify(target: BlogSite): Promise<void> {
    setVerifying(target.id)
    noteSite(target.id, '')
    try {
      const { verified, detail } = await blogPublisherApi.verify(target.id)
      if (!verified) noteSite(target.id, detail)
    } catch (err) {
      noteSite(target.id, message(err))
    } finally {
      setVerifying(null)
      void refresh()
    }
  }

  async function remove(target: BlogSite): Promise<void> {
    setConfirming(null)
    try {
      await blogPublisherApi.removeSite(target.id)
    } catch (err) {
      noteSite(target.id, message(err))
    }
    void refresh()
  }

  async function submit(): Promise<void> {
    setComposeError('')
    setResult(null)
    if (!site) return
    if (!draft.title.trim() || !draft.markdown.trim()) {
      setComposeError('A post needs a title and some text.')
      return
    }
    const time = new Date(scheduledAt)
    if (schedule && Number.isNaN(time.getTime())) {
      setComposeError('Pick a date and time, or untick “Schedule for later”.')
      return
    }
    setBusy(true)
    try {
      const post = await blogPublisherApi.createPost({
        siteId: site.id,
        title: draft.title,
        slug: draft.slug,
        markdown: draft.markdown,
        excerpt: draft.excerpt,
        coverUrl: draft.coverUrl,
        coverAlt: draft.coverAlt,
        categories: site.kind === 'wordpress' ? list(draft.categories) : [],
        tags: list(draft.tags),
        libraryItemId: draft.libraryItemId || undefined,
        scheduledAt: schedule ? time.toISOString() : undefined
      })
      setResult(post)
      // A failed post keeps its text in the composer, where it can be put right.
      if (post.status !== 'failed') {
        setDraft(EMPTY_DRAFT)
        setSchedule(false)
        setScheduledAt('')
        setPreview(false)
      }
      void refresh()
    } catch (err) {
      setComposeError(message(err))
    } finally {
      setBusy(false)
    }
  }

  async function act(post: BlogPost, action: 'cancelPost' | 'retryPost'): Promise<void> {
    setConfirming(null)
    setActingOn(post.id)
    setPostErrors((current) => ({ ...current, [post.id]: '' }))
    try {
      await blogPublisherApi[action](post.id)
    } catch (err) {
      setPostErrors((current) => ({ ...current, [post.id]: message(err) }))
    } finally {
      setActingOn(null)
      void refresh()
    }
  }

  function editAsNew(post: BlogPost): void {
    setDraft({
      title: post.title,
      slug: post.slug,
      markdown: post.markdown,
      excerpt: post.excerpt,
      coverUrl: post.cover_url,
      coverAlt: post.cover_alt,
      categories: post.categories.join(', '),
      tags: post.tags.join(', '),
      libraryItemId: post.library_item_id ?? '',
      images: post.cover_url ? [post.cover_url] : []
    })
    setSiteId(post.site_id)
    setResult(null)
    composer.current?.scrollIntoView({ behavior: 'smooth' })
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 28 }}>
      {loadError && (
        <div role="alert" style={problem}>
          {loadError}
        </div>
      )}

      <section>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, marginBottom: 12 }}>
          <div>
            <div style={heading}>Your sites</div>
            <div style={{ ...hint, marginTop: 2 }}>Connect a site and verify it is yours before publishing to it.</div>
          </div>
          <button type="button" style={secondaryButtonSmall} onClick={() => setEditing('new')}>
            + Connect a site
          </button>
        </div>

        {sites?.length === 0 && (
          <div
            style={{
              border: '2px dashed var(--border)',
              borderRadius: 20,
              padding: 34,
              textAlign: 'center',
              font: "700 15px 'Kalam'",
              color: 'var(--ink-fainter-2)'
            }}
          >
            No sites yet. WordPress and plain HTML websites both work.
          </div>
        )}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {(sites ?? []).map((s) => (
            <div
              key={s.id}
              style={{
                background: 'var(--surface)',
                border: '2.5px solid var(--border)',
                borderRadius: 16,
                padding: '13px 16px',
                boxShadow: 'var(--shadow-sm)'
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                <span style={tag}>{s.kind === 'wordpress' ? 'WordPress' : 'HTML'}</span>
                <div style={{ flex: 1, minWidth: 200 }}>
                  <div style={{ font: "700 15px 'Kalam'", color: 'var(--ink)' }}>{s.name}</div>
                  <div style={{ font: "600 12px 'Quicksand'", color: 'var(--ink-faint)' }}>{s.url}</div>
                </div>
                <SiteState site={s} verifying={verifying === s.id} />
                {confirming === s.id ? (
                  <>
                    <span style={{ ...hint, marginTop: 0 }}>Remove it? Posts already on the site stay there.</span>
                    <button type="button" style={danger} onClick={() => void remove(s)}>
                      Remove
                    </button>
                    <button type="button" style={secondaryButtonSmall} onClick={() => setConfirming(null)}>
                      Keep
                    </button>
                  </>
                ) : (
                  <>
                    {s.hasSecret && (
                      <button
                        type="button"
                        style={secondaryButtonSmall}
                        disabled={Boolean(verifying)}
                        onClick={() => void verify(s)}
                      >
                        {s.verifiedAt ? 'Check again' : 'Verify'}
                      </button>
                    )}
                    <button type="button" style={secondaryButtonSmall} onClick={() => setEditing(s)}>
                      Edit
                    </button>
                    <button type="button" style={secondaryButtonSmall} onClick={() => setConfirming(s.id)}>
                      Remove
                    </button>
                  </>
                )}
              </div>
              {s.kind === 'wordpress' && s.config.author && (
                <div style={hint}>Posts appear as written by {s.config.author}.</div>
              )}
              {siteNotes[s.id] && (
                <div role="alert" style={{ ...problem, marginTop: 8 }}>
                  {siteNotes[s.id]}
                </div>
              )}
            </div>
          ))}
        </div>
      </section>

      <section ref={composer}>
        <div style={{ ...heading, marginBottom: 12 }}>Publish a post</div>
        <div style={{ ...card, display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div style={{ display: 'flex', gap: 12 }}>
            <div style={{ flex: 1 }}>
              <label style={label} htmlFor="post-site">
                Site
              </label>
              <select
                id="post-site"
                value={site?.id ?? ''}
                onChange={(e) => setSiteId(e.target.value)}
                style={select}
                disabled={ready.length === 0}
              >
                {ready.length === 0 && <option value="">Verify a site first</option>}
                {ready.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
            <div style={{ flex: 1 }}>
              <label style={label} htmlFor="post-library">
                Start from your Library
              </label>
              <select
                id="post-library"
                value={draft.libraryItemId}
                onChange={(e) => e.target.value && void loadFromLibrary(e.target.value)}
                style={select}
              >
                <option value="">{articles.length ? 'Choose an article…' : 'No articles saved yet'}</option>
                {articles.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.title}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div style={{ display: 'flex', gap: 12 }}>
            <div style={{ flex: 2 }}>
              <label style={label} htmlFor="post-title">
                Title
              </label>
              <input id="post-title" value={draft.title} onChange={(e) => set('title', e.target.value)} style={textInput} />
            </div>
            <div style={{ flex: 1 }}>
              <label style={label} htmlFor="post-slug">
                Page address
              </label>
              <input
                id="post-slug"
                value={draft.slug}
                onChange={(e) => set('slug', e.target.value)}
                style={textInput}
                placeholder="Made from the title"
              />
            </div>
          </div>

          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
              <label style={label} htmlFor="post-body">
                Text (Markdown)
              </label>
              <button type="button" style={link} onClick={() => setPreview(!preview)}>
                {preview ? 'Edit' : 'Preview'}
              </button>
            </div>
            {preview ? (
              <div
                style={{
                  border: '2px solid var(--border)',
                  borderRadius: 12,
                  padding: '4px 18px 18px',
                  maxHeight: 460,
                  overflowY: 'auto'
                }}
              >
                <MarkdownPanel markdown={draft.markdown} />
              </div>
            ) : (
              <textarea
                id="post-body"
                rows={12}
                value={draft.markdown}
                onChange={(e) => set('markdown', e.target.value)}
                style={{ ...textarea, resize: 'vertical' }}
              />
            )}
          </div>

          {draft.images.length > 0 && (
            <div>
              <div style={label}>Pictures</div>
              <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
                {draft.images.map((url) => {
                  const isCover = draft.coverUrl === url
                  return (
                    <div key={url} style={{ width: 150 }}>
                      <BackendImage
                        url={url}
                        alt=""
                        saveable={false}
                        style={{
                          width: 150,
                          height: 94,
                          objectFit: 'cover',
                          display: 'block',
                          borderRadius: 10,
                          border: isCover ? '3px solid var(--accent)' : '2px solid var(--border)'
                        }}
                      />
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 5 }}>
                        <button type="button" style={link} onClick={() => set('coverUrl', isCover ? '' : url)}>
                          {isCover ? 'Cover ✓' : 'Use as cover'}
                        </button>
                        <button
                          type="button"
                          style={link}
                          onClick={() => set('markdown', `${draft.markdown.trimEnd()}\n\n![](${encodeURI(url)})\n`)}
                        >
                          Add to text
                        </button>
                      </div>
                    </div>
                  )
                })}
              </div>
              {draft.coverUrl && (
                <input
                  aria-label="Cover description"
                  value={draft.coverAlt}
                  onChange={(e) => set('coverAlt', e.target.value)}
                  style={{ ...textInput, marginTop: 10 }}
                  placeholder="Describe the cover for people who can't see it (optional)"
                />
              )}
            </div>
          )}

          <div>
            <label style={label} htmlFor="post-excerpt">
              Short description
            </label>
            <input
              id="post-excerpt"
              value={draft.excerpt}
              maxLength={500}
              onChange={(e) => set('excerpt', e.target.value)}
              style={textInput}
              placeholder="Shown in post lists. Made from the first lines if blank."
            />
          </div>

          <div style={{ display: 'flex', gap: 12 }}>
            {site?.kind === 'wordpress' && (
              <div style={{ flex: 1 }}>
                <label style={label} htmlFor="post-categories">
                  Categories
                </label>
                <input
                  id="post-categories"
                  value={draft.categories}
                  onChange={(e) => set('categories', e.target.value)}
                  style={textInput}
                  placeholder="News, Guides"
                />
              </div>
            )}
            <div style={{ flex: 1 }}>
              <label style={label} htmlFor="post-tags">
                Tags
              </label>
              <input
                id="post-tags"
                value={draft.tags}
                onChange={(e) => set('tags', e.target.value)}
                style={textInput}
                placeholder="Separate with commas"
              />
              {site?.kind === 'html' && !site.config.template?.includes('{{tags}}') && (
                <div style={hint}>The built-in design does not show tags. Your own page template can, with {'{{tags}}'}.</div>
              )}
            </div>
          </div>

          <div>
            <label
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 10,
                font: "700 13px 'Quicksand'",
                color: 'var(--ink-muted)'
              }}
            >
              <input type="checkbox" checked={schedule} onChange={(e) => setSchedule(e.target.checked)} />
              Schedule for later
            </label>
            {schedule && (
              <input
                aria-label="Date and time"
                type="datetime-local"
                value={scheduledAt}
                onChange={(e) => setScheduledAt(e.target.value)}
                style={{ ...textInput, width: 'auto', marginLeft: 12 }}
              />
            )}
            {schedule && site && (
              <div style={hint}>
                {site.kind === 'wordpress'
                  ? 'WordPress holds the post and publishes it, even with this app closed.'
                  : 'This app has to be open at that time. If it is closed, the post goes out the next time you open it.'}
              </div>
            )}
          </div>

          {composeError && (
            <div role="alert" style={problem}>
              {composeError}
            </div>
          )}

          <button
            type="button"
            style={{ ...primaryButton, opacity: busy || !site ? 0.6 : 1, cursor: site ? 'pointer' : 'not-allowed' }}
            disabled={busy || !site}
            onClick={() => void submit()}
          >
            {busy ? (schedule ? 'Scheduling…' : 'Publishing…') : schedule ? 'Schedule post' : 'Publish now'}
          </button>

          {result && <Outcome post={result} />}
        </div>
      </section>

      <section>
        <div style={{ ...heading, marginBottom: 12 }}>Scheduled and published</div>
        {posts.length === 0 && <div style={{ ...hint, marginTop: 0 }}>Nothing yet.</div>}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {posts.map((post) => {
            const waiting = post.status === 'scheduled' || post.status === 'scheduled_remote'
            const acting = actingOn === post.id
            const error = postErrors[post.id] || post.error
            const siteName = sites?.find((s) => s.id === post.site_id)?.name ?? 'Removed site'
            return (
              <div
                key={post.id}
                style={{ background: 'var(--surface)', border: '2px solid var(--border)', borderRadius: 14, padding: '11px 16px' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                  <div style={{ flex: 1, minWidth: 220 }}>
                    <div style={{ font: "700 14px 'Quicksand'", color: 'var(--ink)' }}>{post.title}</div>
                    <div style={{ font: "600 12px 'Quicksand'", color: 'var(--ink-faint)' }}>
                      {siteName} · {STATUS_LABEL[post.status]}
                      {waiting && post.scheduled_at
                        ? ` for ${when(post.scheduled_at)}`
                        : ` · ${when(post.published_at ?? post.updated_at)}`}
                    </div>
                  </div>
                  {post.remote_url && post.status === 'published' && <PageLink url={post.remote_url} />}
                  {post.status === 'failed' && (
                    <button
                      type="button"
                      style={secondaryButtonSmall}
                      disabled={Boolean(actingOn)}
                      onClick={() => void act(post, 'retryPost')}
                    >
                      {acting ? 'Trying…' : 'Try again'}
                    </button>
                  )}
                  {(post.status === 'failed' || post.status === 'cancelled') && (
                    <button type="button" style={secondaryButtonSmall} onClick={() => editAsNew(post)}>
                      Edit as new post
                    </button>
                  )}
                  {waiting && confirming === post.id && (
                    <>
                      <button type="button" style={danger} onClick={() => void act(post, 'cancelPost')}>
                        Cancel this post
                      </button>
                      <button type="button" style={secondaryButtonSmall} onClick={() => setConfirming(null)}>
                        Keep
                      </button>
                    </>
                  )}
                  {waiting && confirming !== post.id && (
                    <button
                      type="button"
                      style={secondaryButtonSmall}
                      disabled={Boolean(actingOn)}
                      onClick={() => setConfirming(post.id)}
                    >
                      {acting ? 'Cancelling…' : 'Cancel'}
                    </button>
                  )}
                </div>
                {error && <div style={{ ...problem, marginTop: 6 }}>{error}</div>}
                {post.notice && <div style={hint}>{post.notice}</div>}
              </div>
            )
          })}
        </div>
      </section>

      {editing && (
        <BlogSiteModal
          site={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(saved) => {
            setEditing(null)
            void refresh().then(() => verify(saved))
          }}
        />
      )}
    </div>
  )
}

function SiteState({ site, verifying }: { site: BlogSite; verifying: boolean }): React.JSX.Element {
  const good = Boolean(site.verifiedAt) && site.hasSecret
  const text = verifying
    ? 'Verifying…'
    : !site.hasSecret
      ? 'Password or key needed'
      : site.verifiedAt
        ? 'Ownership verified'
        : 'Not verified'
  return (
    <span
      style={{ display: 'inline-flex', alignItems: 'center', gap: 6, font: "700 12px 'Quicksand'", color: 'var(--ink-muted)' }}
    >
      <span
        style={{ width: 8, height: 8, borderRadius: '50%', background: good ? 'var(--tool-distribute)' : 'var(--ink-fainter)' }}
      />
      {text}
    </span>
  )
}

function Outcome({ post }: { post: BlogPost }): React.JSX.Element {
  if (post.status === 'failed') {
    return (
      <div role="alert" style={problem}>
        {post.error}
      </div>
    )
  }
  return (
    <div role="status" style={{ font: "700 13px/1.6 'Quicksand'", color: 'var(--ink)' }}>
      {post.status === 'published'
        ? 'Published. '
        : `Scheduled${post.scheduled_at ? ` for ${when(post.scheduled_at)}` : ''}. `}
      {post.notice || post.error}{' '}
      {post.remote_url && post.status === 'published' && <PageLink url={post.remote_url} />}
    </div>
  )
}

function PageLink({ url }: { url: string }): React.JSX.Element {
  return (
    <button type="button" style={link} onClick={() => void window.api.openExternal(url)}>
      Open page →
    </button>
  )
}
