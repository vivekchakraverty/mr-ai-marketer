import { useState } from 'react'
import { generateCaption, type GenerateCaptionResponse } from '../api/client'
import { refreshLibrary } from '../state/actions'
import { useAppStore } from '../state/store'
import type { CaptionFields } from '../state/types'
import ScreenBackdrop from '../components/ScreenBackdrop'
import SaveButton from '../components/SaveButton'
import { label, primaryButton, select, textInput } from '../styles/styleKit'

// The niches the model was trained on. Others work, but the model has seen less of them.
const NICHES = [
  'Beauty & cosmetics',
  'Education',
  'Electronics',
  'Entertainment & events',
  'Fashion & apparel',
  'Fitness & wellness',
  'Gaming',
  'Grocery & retail',
  'Restaurants & cafes',
  'Small-business promotions',
  'Travel & hospitality'
]

const KINDS: { value: CaptionFields['contentType']; text: string }[] = [
  { value: 'ig_post', text: 'Instagram post' },
  { value: 'ig_reel', text: 'Instagram Reel' },
  { value: 'fb_post', text: 'Facebook post' },
  { value: 'fb_ad', text: 'Facebook/Instagram ad' }
]

const RULE_NAMES: Record<string, string> = {
  length: 'length',
  hashtags: 'hashtag count',
  emojis: 'emoji count',
  cta: 'call to action',
  question: 'question',
  clean: 'formatting'
}

const numInput = { ...textInput, width: '100%' } as const

export default function CaptionWriter(): React.JSX.Element {
  const f = useAppStore((s) => s.fields.caption)
  const setField = useAppStore((s) => s.setCaptionField)
  const goCreate = useAppStore((s) => s.goCreate)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<GenerateCaptionResponse | null>(null)
  const [copied, setCopied] = useState(-1)
  const [customNiche, setCustomNiche] = useState(NICHES.includes(f.niche) ? '' : f.niche)
  const nicheChoice = NICHES.includes(f.niche) ? f.niche : 'Other'

  async function handleGenerate(): Promise<void> {
    if (!f.niche.trim()) return
    setLoading(true)
    setError('')
    setResult(null)
    try {
      setResult(await generateCaption(f))
      void refreshLibrary()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  async function copy(i: number, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(i)
      setTimeout(() => setCopied(-1), 2000)
    } catch {
      // Clipboard access can fail silently on some platforms — not worth an error.
    }
  }

  const missed = result ? Object.entries(result.checks).filter(([, ok]) => !ok).map(([k]) => RULE_NAMES[k] ?? k) : []

  return (
    <div style={{ maxWidth: 900, margin: '0 auto', padding: '22px 34px 60px' }}>
      <ScreenBackdrop video="social" />
      <div
        style={{ font: "700 13px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer', marginBottom: 14 }}
        onClick={goCreate}
      >
        ← Create
      </div>
      <div style={{ marginBottom: 20 }}>
        <div style={{ font: "700 30px 'Kalam'", color: 'var(--ink)' }}>FB + IG Caption Writer</div>
        <div style={{ font: "600 14px 'Quicksand'", color: 'var(--ink-muted)', marginTop: 4 }}>
          A model fine-tuned on Facebook and Instagram captions that out-performed their own accounts. It writes eight
          and keeps the first that follows every rule you set.
        </div>
      </div>

      <div
        style={{
          background: 'var(--surface)',
          border: '2.5px solid var(--border)',
          borderRadius: 20,
          padding: 18,
          boxShadow: 'var(--shadow-md)',
          display: 'flex',
          flexDirection: 'column',
          gap: 14
        }}
      >
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          <div style={{ flex: '1 1 200px' }}>
            <label style={label}>Format</label>
            <select
              value={f.contentType}
              onChange={(e) => setField('contentType', e.target.value as CaptionFields['contentType'])}
              style={select}
            >
              {KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.text}
                </option>
              ))}
            </select>
          </div>
          <div style={{ flex: '1 1 220px' }}>
            <label style={label}>Niche</label>
            <select
              value={nicheChoice}
              onChange={(e) => setField('niche', e.target.value === 'Other' ? customNiche : e.target.value)}
              style={select}
            >
              {NICHES.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
              <option value="Other">Other…</option>
            </select>
            {nicheChoice === 'Other' && (
              <input
                type="text"
                value={customNiche}
                onChange={(e) => {
                  setCustomNiche(e.target.value)
                  setField('niche', e.target.value)
                }}
                placeholder="e.g. Pet supplies"
                style={{ ...textInput, marginTop: 8 }}
              />
            )}
          </div>
        </div>
        <div>
          <label style={label}>Topic</label>
          <input
            type="text"
            value={f.topic}
            onChange={(e) => setField('topic', e.target.value)}
            placeholder="e.g. new winter menu, hot chocolate"
            style={textInput}
          />
        </div>
        <div>
          <label style={label}>What the post shows</label>
          <input
            type="text"
            value={f.media}
            onChange={(e) => setField('media', e.target.value)}
            placeholder="e.g. Image, or Video, 12 s, vertical, or Carousel of 5"
            style={textInput}
          />
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          {(
            [
              ['words', 'Words', 5, 300],
              ['hashtags', 'Hashtags', 0, 30],
              ['emojis', 'Emojis', 0, 20]
            ] as const
          ).map(([key, text, min, max]) => (
            <div key={key} style={{ flex: '1 1 110px' }}>
              <label style={label}>{text}</label>
              <input
                type="number"
                min={min}
                max={max}
                value={f[key]}
                onChange={(e) => setField(key, Math.max(min, Math.min(max, Number(e.target.value) || 0)))}
                style={numInput}
              />
            </div>
          ))}
          <div style={{ flex: '2 1 220px' }}>
            <label style={label}>Call to action (optional)</label>
            <input
              type="text"
              value={f.cta}
              onChange={(e) => setField('cta', e.target.value)}
              placeholder="e.g. link in bio"
              style={textInput}
            />
          </div>
        </div>
        {f.contentType === 'fb_ad' && (
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            <div style={{ flex: '1 1 200px' }}>
              <label style={label}>Ad button (optional)</label>
              <input
                type="text"
                value={f.button}
                onChange={(e) => setField('button', e.target.value)}
                placeholder="e.g. Shop now"
                style={textInput}
              />
            </div>
            <div style={{ flex: '2 1 260px' }}>
              <label style={label}>Ad headline (optional)</label>
              <input
                type="text"
                value={f.headline}
                onChange={(e) => setField('headline', e.target.value)}
                style={textInput}
              />
            </div>
          </div>
        )}
        <label style={{ ...label, display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
          <input type="checkbox" checked={f.question} onChange={(e) => setField('question', e.target.checked)} />
          Ask the audience a question
        </label>
        <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
          <div
            style={{ ...primaryButton, padding: '11px 26px', display: 'inline-block', opacity: loading ? 0.6 : 1 }}
            onClick={loading ? undefined : handleGenerate}
          >
            {loading ? 'Writing…' : 'Write it'}
          </div>
          <div style={{ font: "600 12.5px 'Quicksand'", color: 'var(--ink-muted)' }}>
            Runs on your own Modal GPU (Settings › Caption Writer GPU). A few seconds, or about 2 minutes when the GPU
            has gone to sleep.
          </div>
        </div>
        {error && <div style={{ font: "700 12.5px 'Quicksand'", color: '#a34a3a' }}>{error}</div>}
      </div>

      {result && (
        <div
          style={{
            marginTop: 18,
            background: 'var(--surface-tint)',
            border: '2.5px solid var(--border)',
            borderRadius: 20,
            boxShadow: 'var(--shadow-md)',
            padding: '24px 26px',
            display: 'flex',
            flexDirection: 'column',
            gap: 12
          }}
        >
          {[result.caption, ...result.alternatives].map((text, i) => (
            <div key={i}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                <div
                  style={{
                    font: "700 11px 'Quicksand'",
                    letterSpacing: '.14em',
                    textTransform: 'uppercase',
                    color: i === 0 ? 'var(--accent)' : 'var(--ink-faint)'
                  }}
                >
                  {i === 0 ? 'Your caption' : `Alternative ${i}`}
                </div>
                <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
                  <div
                    style={{ font: "700 12.5px 'Quicksand'", color: 'var(--ink-muted)', cursor: 'pointer' }}
                    onClick={() => void copy(i, text)}
                  >
                    {copied === i ? 'Copied ✓' : 'Copy'}
                  </div>
                  {i === 0 && (
                    <SaveButton
                      libraryId={result.libraryId}
                      tool="Caption"
                      title={f.topic.trim().slice(0, 60) || 'Caption'}
                      subtitle={`Caption · ${f.niche}`}
                      content={text}
                    />
                  )}
                </div>
              </div>
              <div
                style={{
                  background: 'var(--surface)',
                  border: '2px solid var(--border-tint-2)',
                  borderRadius: 14,
                  padding: 18,
                  font: "600 14px/1.65 'Quicksand'",
                  color: 'var(--ink-body)',
                  whiteSpace: 'pre-wrap'
                }}
              >
                {text}
              </div>
            </div>
          ))}
          <div style={{ font: "600 12px 'Quicksand'", color: 'var(--ink-faint)' }}>
            {result.allRulesMet
              ? `Follows every rule you set (${result.candidatesPassing} of ${result.candidates} drafts did).`
              : `No draft followed every rule; this one misses: ${missed.join(', ')}.`}{' '}
            {result.seconds}s.
          </div>
        </div>
      )}
    </div>
  )
}
