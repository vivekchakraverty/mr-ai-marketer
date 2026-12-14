import { useState } from 'react'
import { blogPublisherApi, type BlogPost, type BlogSite } from '../api/blogPublisher'
import { card, primaryButton, secondaryButtonSmall } from '../styles/styleKit'
import BlogPostFields from './BlogPostFields'
import { ConfirmButton, EMPTY_DRAFT, Outcome, draftFromPost, heading, message, problem, readDraft } from './blogShared'

interface Props {
  site: BlogSite
  /** Null for a new post. */
  post: BlogPost | null
  onClose: () => void
}

/** Writes a post, or edits one that is waiting or live, and publishes it through the Blog
 * Publisher: at once or on its schedule. */
export default function SitePostEditor({ site, post, onClose }: Props): React.JSX.Element {
  const [saved, setSaved] = useState(post)
  const [draft, setDraft] = useState(() => (post ? draftFromPost(post) : EMPTY_DRAFT))
  const [dirty, setDirty] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<BlogPost | null>(null)

  const isLive = saved?.status === 'published'
  // A waiting or failed change belongs to the live post it changes, address included.
  const isChange = Boolean(saved && saved.page_id !== saved.id)

  async function submit(): Promise<void> {
    const input = readDraft(draft, site)
    if (typeof input === 'string') {
      setError(input)
      return
    }
    setBusy(true)
    setError('')
    setResult(null)
    try {
      const next = saved ? await blogPublisherApi.editPost(saved.id, input) : await blogPublisherApi.createPost(input)
      // A live post with a change waiting is edited through that change from now on, and a
      // post that failed is corrected rather than started again.
      setSaved(next)
      setResult(next)
      setDraft((current) => ({ ...current, slug: next.slug }))
      if (next.status !== 'failed') setDirty(false)
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 12 }}>
        {dirty ? (
          <ConfirmButton
            label="← Back"
            confirmLabel="Leave without saving"
            question="Your changes have not been saved."
            open={leaving}
            busy={busy}
            onOpen={setLeaving}
            onConfirm={onClose}
          />
        ) : (
          <button type="button" style={secondaryButtonSmall} disabled={busy} onClick={onClose}>
            ← Back
          </button>
        )}
        <div style={heading}>{saved ? 'Edit post' : `New post on ${site.name}`}</div>
      </div>
      <div style={{ ...card, display: 'flex', flexDirection: 'column', gap: 16 }}>
        <BlogPostFields
          draft={draft}
          site={site}
          fixedSlug={isLive || isChange}
          onChange={(change) => {
            setDraft(change)
            setDirty(true)
            setResult(null)
          }}
        />
        {error && (
          <div role="alert" style={problem}>
            {error}
          </div>
        )}
        <button
          type="button"
          style={{ ...primaryButton, opacity: busy ? 0.6 : 1 }}
          disabled={busy}
          onClick={() => void submit()}
        >
          {busy
            ? draft.schedule
              ? 'Scheduling…'
              : 'Publishing…'
            : draft.schedule
              ? isLive
                ? 'Schedule this change'
                : 'Schedule post'
              : isLive
                ? 'Update the live post'
                : 'Publish now'}
        </button>
        {result && <Outcome post={result} />}
      </div>
    </div>
  )
}
