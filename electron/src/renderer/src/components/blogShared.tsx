// What the Blog sites screen and the website editor both use.
import type { BlogPost, BlogSite, PostInput } from '../api/blogPublisher'
import { secondaryButtonSmall } from '../styles/styleKit'

export interface Draft {
  title: string
  slug: string
  markdown: string
  excerpt: string
  coverUrl: string
  coverAlt: string
  categories: string
  tags: string
  libraryItemId: string
  /** Pictures that belong to the article, offered as a cover or to put in the text. */
  images: string[]
  schedule: boolean
  /** As a datetime-local field holds it: local time, no zone. */
  scheduledAt: string
}

export const EMPTY_DRAFT: Draft = {
  title: '',
  slug: '',
  markdown: '',
  excerpt: '',
  coverUrl: '',
  coverAlt: '',
  categories: '',
  tags: '',
  libraryItemId: '',
  images: [],
  schedule: false,
  scheduledAt: ''
}

export const STATUS_LABEL: Record<BlogPost['status'], string> = {
  scheduled: 'Scheduled',
  scheduled_remote: 'Scheduled in WordPress',
  publishing: 'Publishing…',
  published: 'Published',
  failed: 'Failed',
  cancelled: 'Cancelled',
  replaced: 'Replaced by a later edit',
  deleted: 'Deleted'
}

export const hint = { font: "600 12px/1.55 'Quicksand'", color: 'var(--ink-faint)', marginTop: 5 } as const
export const heading = { font: "700 18px 'Kalam'", color: 'var(--ink)' } as const
export const problem = { font: "700 12.5px/1.5 'Quicksand'", color: 'var(--danger-ink)' } as const
export const danger = { ...secondaryButtonSmall, color: 'var(--danger-ink)' } as const
export const link = {
  border: 0,
  background: 'none',
  padding: 0,
  font: "700 12px 'Quicksand'",
  color: 'var(--accent-deep)',
  cursor: 'pointer'
} as const
export const rowCard = {
  background: 'var(--surface)',
  border: '2px solid var(--border)',
  borderRadius: 14,
  padding: '11px 16px'
} as const

export const message = (err: unknown): string => (err instanceof Error ? err.message : String(err))
export const when = (iso: string): string =>
  new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

const list = (text: string): string[] =>
  text
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean)

function localInput(iso: string): string {
  const date = new Date(iso)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

/** The app's own pictures used in a post's text. */
function picturesIn(markdown: string): string[] {
  return [...markdown.matchAll(/!\[[^\]]*\]\((\/outputs\/[^)\s]+)/g)].map((m) => {
    try {
      return decodeURI(m[1])
    } catch {
      return m[1]
    }
  })
}

export function draftFromPost(post: BlogPost): Draft {
  const waiting = post.status === 'scheduled' && Boolean(post.scheduled_at)
  return {
    title: post.title,
    slug: post.slug,
    markdown: post.markdown,
    excerpt: post.excerpt,
    coverUrl: post.cover_url,
    coverAlt: post.cover_alt,
    categories: post.categories.join(', '),
    tags: post.tags.join(', '),
    libraryItemId: post.library_item_id ?? '',
    images: [...new Set([...(post.cover_url ? [post.cover_url] : []), ...picturesIn(post.markdown)])],
    schedule: waiting,
    scheduledAt: waiting && post.scheduled_at ? localInput(post.scheduled_at) : ''
  }
}

/** What to send, or the reason it cannot be sent yet. */
export function readDraft(draft: Draft, site: BlogSite): PostInput | string {
  if (!draft.title.trim() || !draft.markdown.trim()) return 'A post needs a title and some text.'
  const time = new Date(draft.scheduledAt)
  if (draft.schedule && Number.isNaN(time.getTime())) return 'Pick a date and time, or untick “Schedule for later”.'
  return {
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
    scheduledAt: draft.schedule ? time.toISOString() : undefined
  }
}

export function PageLink({ url }: { url: string }): React.JSX.Element {
  return (
    <button type="button" style={link} onClick={() => void window.api.openExternal(url)}>
      Open page →
    </button>
  )
}

export function Outcome({ post }: { post: BlogPost }): React.JSX.Element {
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

/** A button that asks "are you sure?" in the page. Not window.confirm: see the note in
 * Distribute about what a native dialog does to Electron's date picker. */
export function ConfirmButton({
  label,
  confirmLabel,
  question,
  open,
  busy,
  onOpen,
  onConfirm
}: {
  label: string
  confirmLabel: string
  question?: string
  open: boolean
  busy?: boolean
  onOpen: (open: boolean) => void
  onConfirm: () => void
}): React.JSX.Element {
  if (!open) {
    return (
      <button type="button" style={secondaryButtonSmall} disabled={busy} onClick={() => onOpen(true)}>
        {label}
      </button>
    )
  }
  return (
    <>
      {question && <span style={{ ...hint, marginTop: 0 }}>{question}</span>}
      <button type="button" style={danger} disabled={busy} onClick={onConfirm}>
        {confirmLabel}
      </button>
      <button type="button" style={secondaryButtonSmall} disabled={busy} onClick={() => onOpen(false)}>
        Keep
      </button>
    </>
  )
}

/** A page from somebody's website, shown without letting it run anything. */
export function PagePreview({ html, base, title }: { html: string; base: string; title: string }): React.JSX.Element {
  // Its own pictures and styles are addressed relative to where the page lives.
  const tagged = `<base href="${base.replace(/&/g, '&amp;').replace(/"/g, '&quot;')}">`
  const withBase = /<head[^>]*>/i.test(html) ? html.replace(/<head[^>]*>/i, (head) => head + tagged) : tagged + html
  return (
    <iframe
      // A new frame for each page: one given new content while still loading can stay blank.
      key={withBase}
      title={title}
      sandbox=""
      srcDoc={withBase}
      style={{ width: '100%', height: 560, border: '2px solid var(--border)', borderRadius: 12, background: '#fff' }}
    />
  )
}
