import { useEffect, useState } from 'react'
import type { BlogSite } from '../api/blogPublisher'
import { siteCmsApi } from '../api/siteCms'
import { label, secondaryButtonSmall, textInput, textarea } from '../styles/styleKit'
import BackendImage from './BackendImage'
import { PagePreview, hint, link, message, problem, readDraft, type Draft } from './blogShared'
import MarkdownPanel from './MarkdownPanel'
import PictureButton from './PictureButton'

interface Props {
  draft: Draft
  onChange: (change: (current: Draft) => Draft) => void
  site: BlogSite | null
  /** A live page keeps its address, because other sites may link to it. */
  fixedSlug?: boolean
}

/** Everything about a blog post except which site it goes to and the button that sends it. */
export default function BlogPostFields({ draft, onChange, site, fixedSlug = false }: Props): React.JSX.Element {
  const [preview, setPreview] = useState(false)
  const [pictureError, setPictureError] = useState('')

  function set<K extends keyof Draft>(field: K, value: Draft[K]): void {
    onChange((current) => ({ ...current, [field]: value }))
  }

  return (
    <>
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
            disabled={fixedSlug}
            onChange={(e) => set('slug', e.target.value)}
            style={{ ...textInput, opacity: fixedSlug ? 0.65 : 1 }}
            placeholder="Made from the title"
          />
          {fixedSlug && <div style={hint}>Stays the same so that links to it keep working.</div>}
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
        {!preview && (
          <textarea
            id="post-body"
            rows={12}
            value={draft.markdown}
            onChange={(e) => set('markdown', e.target.value)}
            style={{ ...textarea, resize: 'vertical' }}
          />
        )}
        {preview && site?.kind === 'html' && <DesignPreview draft={draft} site={site} />}
        {preview && site?.kind !== 'html' && (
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
        )}
      </div>

      <div>
        <div style={{ ...label, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span>Pictures</span>
          <PictureButton
            style={secondaryButtonSmall}
            onPick={async (file) => {
              setPictureError('')
              try {
                const url = await siteCmsApi.addLocalImage(file)
                onChange((current) => ({ ...current, images: [...current.images, url] }))
              } catch (err) {
                setPictureError(message(err))
              }
            }}
          >
            + Add a picture
          </PictureButton>
        </div>
        {pictureError && (
          <div role="alert" style={{ ...problem, marginBottom: 8 }}>
            {pictureError}
          </div>
        )}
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
          placeholder="Shown in post lists and search results. Made from the first lines if blank."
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
          <input type="checkbox" checked={draft.schedule} onChange={(e) => set('schedule', e.target.checked)} />
          Schedule for later
        </label>
        {draft.schedule && (
          <input
            aria-label="Date and time"
            type="datetime-local"
            value={draft.scheduledAt}
            onChange={(e) => set('scheduledAt', e.target.value)}
            style={{ ...textInput, width: 'auto', marginLeft: 12 }}
          />
        )}
        {draft.schedule && site && (
          <div style={hint}>
            {site.kind === 'wordpress'
              ? 'WordPress holds the post and publishes it, even with this app closed.'
              : 'This app has to be open at that time. If it is closed, the post goes out the next time you open it.'}
          </div>
        )}
      </div>
    </>
  )
}

/** The post in the site's own page design, as publishing would make it. */
function DesignPreview({ draft, site }: { draft: Draft; site: BlogSite }): React.JSX.Element {
  const [html, setHtml] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let gone = false
    const input = readDraft({ ...draft, title: draft.title || 'Untitled', markdown: draft.markdown || ' ', schedule: false }, site)
    if (typeof input === 'string') {
      setError('Write something first.')
      return
    }
    siteCmsApi
      .previewPost(site.id, input)
      .then((page) => !gone && setHtml(page))
      .catch((err) => !gone && setError(message(err)))
    return () => {
      gone = true
    }
  }, [draft, site])

  if (error) return <div style={problem}>{error}</div>
  if (!html) return <div style={hint}>Making the page…</div>
  return (
    <PagePreview html={html} title="Post preview" base={`${site.url}/${site.config.blogPath ? `${site.config.blogPath}/` : ''}`} />
  )
}
