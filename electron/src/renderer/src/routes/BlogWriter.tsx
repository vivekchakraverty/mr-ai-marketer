import { useEffect, useState } from 'react'
import {
  generateBlog,
  listImageStyles,
  redrawBlogImage,
  type BlogIllustration,
  type GenerateBlogResponse,
  type ImageStyle
} from '../api/client'
import BackendImage from '../components/BackendImage'
import BrandVoiceSelect from '../components/BrandVoiceSelect'
import { refreshLibrary } from '../state/actions'
import { useAppStore } from '../state/store'
import { BLOG_GOAL_OPTIONS } from '../state/types'
import SegmentedControl from '../components/SegmentedControl'
import MarkdownPanel from '../components/MarkdownPanel'
import ScreenBackdrop from '../components/ScreenBackdrop'
import SendToDistributionModal from '../components/SendToDistributionModal'
import {
  label,
  paperCard,
  pill,
  primaryButton,
  primaryButtonSmall,
  secondaryButtonSmall,
  select,
  textInput,
  textarea
} from '../styles/styleKit'
import SaveButton from '../components/SaveButton'

export default function BlogWriter(): React.JSX.Element {
  const fields = useAppStore((s) => s.fields.blog)
  const setBlogField = useAppStore((s) => s.setBlogField)
  const requireHf = useAppStore((s) => s.requireHf)
  const goCreate = useAppStore((s) => s.goCreate)
  const openBlogPublisher = useAppStore((s) => s.openBlogPublisher)

  const [result, setResult] = useState<GenerateBlogResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [showSend, setShowSend] = useState(false)
  const [brandVoiceId, setBrandVoiceId] = useState('')
  const [styles, setStyles] = useState<ImageStyle[]>([])
  // Pictures are opt-in and remembered: they cost Hugging Face credits on the user's token.
  const [imageStyle, setImageStyleState] = useState(() => localStorage.getItem('blogWriter.imageStyle') ?? '')
  const [imageCount, setImageCountState] = useState(() => Number(localStorage.getItem('blogWriter.imageCount')) || 3)

  useEffect(() => {
    listImageStyles()
      .then(setStyles)
      .catch(() => setStyles([]))
  }, [])
  function setImageStyle(value: string): void {
    setImageStyleState(value)
    localStorage.setItem('blogWriter.imageStyle', value)
  }
  function setImageCount(value: number): void {
    setImageCountState(value)
    localStorage.setItem('blogWriter.imageCount', String(value))
  }
  const styleHint = styles.find((st) => st.id === imageStyle)?.hint

  // The website rarely changes between articles, so remember it on this machine.
  useEffect(() => {
    if (!fields.siteUrl) {
      const saved = localStorage.getItem('blogWriter.siteUrl')
      if (saved) setBlogField('siteUrl', saved)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  function setSiteUrl(value: string): void {
    setBlogField('siteUrl', value)
    localStorage.setItem('blogWriter.siteUrl', value.trim())
  }

  async function handleGenerate(): Promise<void> {
    if (!requireHf()) return
    if (!fields.topic.trim()) {
      setError('Topic is required.')
      return
    }
    setLoading(true)
    setError('')
    try {
      const res = await generateBlog(fields, brandVoiceId, { imageStyle, imageCount })
      setResult(res)
      void refreshLibrary()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{ maxWidth: 1200, margin: '0 auto', padding: '22px 34px 60px' }}>
      <ScreenBackdrop video="blog" />
      <div style={{ font: "700 13px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer', marginBottom: 14 }} onClick={goCreate}>
        ← Create
      </div>
      <div style={{ display: 'flex', gap: 24, alignItems: 'flex-start' }}>
        <div
          style={{
            width: 330,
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
            <div style={{ font: "700 22px 'Kalam'", color: 'var(--ink)' }}>Blog Writer</div>
            <div style={{ font: "600 12.5px 'Quicksand'", color: 'var(--ink-muted)', marginTop: 2 }}>Fill the brief, then generate.</div>
          </div>

          <div>
            <label style={label}>Topic</label>
            <input value={fields.topic} onChange={(e) => setBlogField('topic', e.target.value)} placeholder="What's the article about?" style={textInput} />
          </div>
          <div>
            <label style={label}>Primary keyword</label>
            <input
              value={fields.primaryKeyword}
              onChange={(e) => setBlogField('primaryKeyword', e.target.value)}
              placeholder="e.g. saas pricing strategy"
              style={textInput}
            />
          </div>
          <div>
            <label style={label}>Secondary keyword</label>
            <input
              value={fields.secondaryKeyword}
              onChange={(e) => setBlogField('secondaryKeyword', e.target.value)}
              placeholder="Optional"
              style={textInput}
            />
          </div>
          <div>
            <label style={label}>Brief</label>
            <textarea
              value={fields.brief}
              onChange={(e) => setBlogField('brief', e.target.value)}
              placeholder="Anything the article must cover."
              rows={3}
              style={textarea}
            />
          </div>
          <div>
            <label style={label}>Your website</label>
            <input
              value={fields.siteUrl ?? ''}
              onChange={(e) => setSiteUrl(e.target.value)}
              placeholder="e.g. example.com — for internal links"
              style={textInput}
            />
            <div style={{ font: "600 11.5px/1.45 'Quicksand'", color: 'var(--ink-muted)', marginTop: 5 }}>
              Optional. 2–3 links to your own pages come from its sitemap; 2–4 outbound links per 1,000 words go to
              relevant Tranco top-1M sites.
            </div>
          </div>
          <div>
            <label style={label}>Content goal</label>
            <SegmentedControl options={BLOG_GOAL_OPTIONS} value={fields.contentGoal} onChange={(v) => setBlogField('contentGoal', v)} />
          </div>
          <BrandVoiceSelect
            value={brandVoiceId}
            onChange={setBrandVoiceId}
            hint="The article will be written in this brand's voice."
          />
          <div>
            <label style={label}>Pictures</label>
            <div style={{ display: 'flex', gap: 8 }}>
              <select value={imageStyle} onChange={(e) => setImageStyle(e.target.value)} style={{ ...select, flex: 1 }}>
                <option value="">None</option>
                {styles.map((st) => (
                  <option key={st.id} value={st.id}>
                    {st.label}
                  </option>
                ))}
              </select>
              <select
                value={imageCount}
                onChange={(e) => setImageCount(Number(e.target.value))}
                disabled={!imageStyle}
                style={{ ...select, width: 70, opacity: imageStyle ? 1 : 0.5 }}
                aria-label="How many pictures"
              >
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </div>
            <div style={{ font: "600 11.5px/1.45 'Quicksand'", color: 'var(--ink-muted)', marginTop: 5 }}>
              {imageStyle
                ? `${styleHint ? styleHint + '. ' : ''}Drawn with free Hugging Face models on your token, each with a caption and alt text that names the primary keyword.`
                : 'Optional AI pictures for the article, in one of 12 styles.'}
            </div>
          </div>
          <div>
            <label style={label}>Target word count</label>
            <input
              type="number"
              min={300}
              max={5000}
              step={100}
              value={fields.targetWordCount}
              onChange={(e) => setBlogField('targetWordCount', Number(e.target.value))}
              style={textInput}
            />
          </div>

          <div style={{ ...primaryButton, opacity: loading ? 0.6 : 1 }} onClick={loading ? undefined : handleGenerate}>
            {loading ? 'Generating…' : 'Generate article'}
          </div>
          {loading && (
            <div style={{ font: "600 12px/1.5 'Quicksand'", color: 'var(--ink-muted)' }}>
              Researching the web, writing, adding links{imageStyle ? ' and drawing pictures' : ''} — this can take a few
              minutes.
            </div>
          )}
          {error && <div style={{ font: "700 12.5px 'Quicksand'", color: '#a34a3a' }}>{error}</div>}
        </div>

        <div style={{ flex: 1 }}>
          {result && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
                <div style={{ display: 'flex', gap: 8 }}>
                  <span style={pill}>{fields.targetWordCount.toLocaleString()} words (target)</span>
                  <span style={pill}>{fields.contentGoal}</span>
                </div>
                <div style={{ display: 'flex', gap: 10 }}>
                  <div
                    style={result.docxPath ? secondaryButtonSmall : { ...secondaryButtonSmall, opacity: 0.5, cursor: 'default' }}
                    onClick={() => result.docxPath && window.api.openFile(result.docxPath)}
                  >
                    Export .docx
                  </div>
                  <SaveButton
                    libraryId={result.libraryId}
                    tool="Blog"
                    title={result.title}
                    subtitle="Blog article"
                    content={result.markdown}
                  />
                  <div style={secondaryButtonSmall} onClick={() => openBlogPublisher(result.libraryId)}>
                    Publish to a site →
                  </div>
                  <div style={primaryButtonSmall} onClick={() => setShowSend(true)}>
                    Send to Distribution →
                  </div>
                </div>
              </div>
              <div style={{ ...paperCard, padding: '38px 44px' }}>
                <div style={{ font: "700 11.5px 'Quicksand'", letterSpacing: '.06em', textTransform: 'uppercase', color: 'var(--ink-placeholder)' }}>
                  Draft · Blog article
                </div>
                <h1 style={{ font: "700 32px/1.25 'Kalam'", color: 'var(--ink)', margin: '12px 0 0' }}>{result.title}</h1>
                <MarkdownPanel markdown={result.markdown} />
                {(result.links.length > 0 || result.linkNotes.length > 0) && <LinksPanel result={result} />}
                {((result.illustrations ?? []).length > 0 || (result.imageNotes ?? []).length > 0) && (
                  <IllustrationsPanel
                    result={result}
                    styles={styles}
                    keyword={fields.primaryKeyword.trim() || fields.topic.trim()}
                    onChange={setResult}
                  />
                )}
                {result.images.length > 0 && (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 12, marginTop: 24 }}>
                    {result.images.map((img, i) => (
                      <figure key={img.url} style={{ margin: 0 }}>
                        <BackendImage
                          url={img.url}
                          alt={img.caption ?? `Illustration ${i + 1}`}
                          style={{ width: '100%', borderRadius: 12, border: '2px solid var(--border-paper)', display: 'block' }}
                        />
                        {img.caption && (
                          <figcaption style={{ font: "600 12px/1.4 'Quicksand'", color: 'var(--ink-faint)', marginTop: 6 }}>
                            {img.caption}
                          </figcaption>
                        )}
                      </figure>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
      {showSend && result && (
        <SendToDistributionModal
          libraryItemId={result.libraryId}
          title={result.title}
          defaultText={result.markdown}
          onClose={() => setShowSend(false)}
        />
      )}
    </div>
  )
}

function LinksPanel({ result }: { result: GenerateBlogResponse }): React.JSX.Element {
  const outbound = result.links.filter((l) => l.kind === 'outbound')
  const internal = result.links.filter((l) => l.kind === 'internal')
  const row = { font: "600 12.5px/1.5 'Quicksand'", color: 'var(--ink-body)', margin: '4px 0 0' }
  const muted = { color: 'var(--ink-faint)' }
  return (
    <div style={{ marginTop: 26, paddingTop: 18, borderTop: '2px dashed var(--border-paper)' }}>
      <div style={{ font: "700 11.5px 'Quicksand'", letterSpacing: '.06em', textTransform: 'uppercase', color: 'var(--ink-placeholder)' }}>
        Links added · {outbound.length} outbound · {internal.length} internal
      </div>
      {result.links.map((l) => (
        <div key={l.url} style={row}>
          <span style={{ ...pill, padding: '1px 8px', fontSize: 11, marginRight: 8 }}>{l.kind === 'outbound' ? 'Out' : 'Internal'}</span>
          “{l.anchor}” →{' '}
          <span style={{ color: 'var(--accent)', cursor: 'pointer' }} onClick={() => void window.api.openExternal(l.url)}>
            {l.domain}
          </span>
          {l.trancoRank != null && <span style={muted}> · Tranco #{l.trancoRank.toLocaleString()}</span>}
          {l.title && <span style={muted}> · {l.title}</span>}
        </div>
      ))}
      {result.linkNotes.map((n) => (
        <div key={n} style={{ ...row, ...muted, fontSize: 12 }}>
          {n}
        </div>
      ))}
    </div>
  )
}

function IllustrationsPanel({
  result,
  styles,
  keyword,
  onChange
}: {
  result: GenerateBlogResponse
  styles: ImageStyle[]
  keyword: string
  onChange: (next: GenerateBlogResponse) => void
}): React.JSX.Element {
  const pictures = result.illustrations ?? []
  return (
    <div style={{ marginTop: 26, paddingTop: 18, borderTop: '2px dashed var(--border-paper)' }}>
      <div style={{ font: "700 11.5px 'Quicksand'", letterSpacing: '.06em', textTransform: 'uppercase', color: 'var(--ink-placeholder)' }}>
        Pictures · {pictures.length}
      </div>
      {pictures.map((pic, i) => (
        <IllustrationCard
          key={pic.url}
          picture={pic}
          styles={styles}
          keyword={keyword}
          libraryId={result.libraryId}
          onRedrawn={(image, markdown) => {
            const illustrations = pictures.map((p, j) => (j === i ? { ...image, heading: p.heading } : p))
            onChange({ ...result, illustrations, markdown: markdown ?? result.markdown })
          }}
        />
      ))}
      {(result.imageNotes ?? []).map((n) => (
        <div key={n} style={{ font: "600 12px/1.5 'Quicksand'", color: 'var(--ink-faint)', marginTop: 6 }}>
          {n}
        </div>
      ))}
    </div>
  )
}

function IllustrationCard({
  picture,
  styles,
  keyword,
  libraryId,
  onRedrawn
}: {
  picture: BlogIllustration
  styles: ImageStyle[]
  keyword: string
  libraryId: string
  onRedrawn: (image: BlogIllustration, markdown: string | null) => void
}): React.JSX.Element {
  const [prompt, setPrompt] = useState(picture.prompt)
  const [style, setStyle] = useState(picture.style)
  const [caption, setCaption] = useState(picture.caption)
  const [alt, setAlt] = useState(picture.alt)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const small = { font: "600 11.5px/1.45 'Quicksand'", color: 'var(--ink-muted)', marginTop: 4 }
  const hasKeyword = !keyword || alt.toLowerCase().includes(keyword.toLowerCase())

  async function redraw(): Promise<void> {
    setBusy(true)
    setMessage('')
    try {
      const res = await redrawBlogImage({ url: picture.url, prompt, style, caption, alt, keyword, libraryId })
      setAlt(res.image.alt)
      setCaption(res.image.caption)
      onRedrawn(res.image, res.markdown)
      setMessage(res.note || 'Redrawn and saved to the article.')
    } catch (err) {
      setMessage(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div style={{ display: 'flex', gap: 16, marginTop: 14, alignItems: 'flex-start' }}>
      <div style={{ width: 220, flexShrink: 0 }}>
        <BackendImage
          url={picture.url}
          alt={alt}
          style={{ width: '100%', borderRadius: 12, border: '2px solid var(--border-paper)', display: 'block' }}
        />
        <div style={small}>
          {picture.heading ? `Under “${picture.heading}”` : 'After the opening'}
          {picture.model ? ` · ${picture.model.split('/').pop()}` : ''}
        </div>
      </div>
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 8 }}>
        <div>
          <label style={label}>Caption</label>
          <input value={caption} onChange={(e) => setCaption(e.target.value)} style={textInput} />
        </div>
        <div>
          <label style={label}>Alt text</label>
          <input value={alt} onChange={(e) => setAlt(e.target.value)} style={textInput} />
          <div style={small}>
            {alt.length}/125 characters
            {hasKeyword ? ' · names the keyword' : ' · the keyword will be added when you redraw'}
          </div>
        </div>
        <div>
          <label style={label}>What to draw</label>
          <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} rows={2} style={textarea} />
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select value={style} onChange={(e) => setStyle(e.target.value)} style={{ ...select, flex: 1 }}>
            {styles.map((st) => (
              <option key={st.id} value={st.id}>
                {st.label}
              </option>
            ))}
          </select>
          <div
            style={{ ...secondaryButtonSmall, opacity: busy ? 0.6 : 1, whiteSpace: 'nowrap' }}
            onClick={busy ? undefined : () => void redraw()}
          >
            {busy ? 'Drawing…' : 'Redraw & save'}
          </div>
        </div>
        {message && <div style={small}>{message}</div>}
      </div>
    </div>
  )
}
