import { useState } from 'react'
import { generateVideoBrief, type GenerateVideoBriefResponse, type VideoBriefShot } from '../api/client'
import { refreshLibrary } from '../state/actions'
import { useAppStore } from '../state/store'
import type { VideoFields } from '../state/types'
import ScreenBackdrop from '../components/ScreenBackdrop'
import SaveButton from '../components/SaveButton'
import { label, primaryButton, select, textInput } from '../styles/styleKit'

// The niches the example briefs cover (backend: app/videobrief/briefs.py NICHES). Anything else still works,
// with examples drawn from every niche, so "Other" is offered rather than forcing a poor fit.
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

const KINDS: { value: VideoFields['contentType']; text: string }[] = [
  { value: 'ig_reel', text: 'Instagram Reel' },
  { value: 'fb_post', text: 'Facebook video' },
  { value: 'fb_ad', text: 'Facebook/Instagram ad' },
  { value: 'ig_post', text: 'Instagram video post' }
]

const card = {
  background: 'var(--surface)',
  border: '2px solid var(--border-tint-2)',
  borderRadius: 14,
  padding: '14px 18px'
} as const
const eyebrow = {
  font: "700 11px 'Quicksand'",
  letterSpacing: '.14em',
  textTransform: 'uppercase',
  color: 'var(--accent)',
  marginBottom: 8
} as const
const body = { font: "600 14px/1.65 'Quicksand'", color: 'var(--ink-body)' } as const

function asText(v: unknown): string {
  if (Array.isArray(v)) return v.map(asText).join(', ')
  if (v && typeof v === 'object') return Object.values(v as Record<string, unknown>).map(asText).join(' · ')
  return v == null ? '' : String(v)
}

function shotLine(s: VideoBriefShot | string): { time: string; text: string } {
  if (typeof s === 'string') return { time: '', text: s }
  const { time, ...rest } = s
  return { time: time ? String(time) : '', text: Object.values(rest).map(asText).filter(Boolean).join(' · ') }
}

export default function VideoBrief(): React.JSX.Element {
  const fields = useAppStore((s) => s.fields.video)
  const setField = useAppStore((s) => s.setVideoField)
  const goCreate = useAppStore((s) => s.goCreate)
  const setCaptionField = useAppStore((s) => s.setCaptionField)
  const openTool = useAppStore((s) => s.openTool)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<GenerateVideoBriefResponse | null>(null)
  const [copied, setCopied] = useState('')
  const [customNiche, setCustomNiche] = useState(NICHES.includes(fields.niche) ? '' : fields.niche)
  const nicheChoice = NICHES.includes(fields.niche) ? fields.niche : 'Other'

  async function handleGenerate(): Promise<void> {
    if (!fields.topic.trim() || !fields.niche.trim()) return
    setLoading(true)
    setError('')
    setResult(null)
    try {
      setResult(await generateVideoBrief(fields.topic.trim(), fields.niche.trim(), fields.contentType, fields.seconds))
      void refreshLibrary()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  async function copy(what: string, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(what)
      setTimeout(() => setCopied(''), 2000)
    } catch {
      // Clipboard access can fail silently on some platforms — not worth an error.
    }
  }

  /** Hand the topic, niche and format to the Caption Writer, so the post's caption matches this video. */
  function writeCaption(): void {
    setCaptionField('topic', fields.topic.trim())
    setCaptionField('niche', fields.niche)
    setCaptionField('contentType', fields.contentType === 'fb_ad' ? 'fb_ad' : fields.contentType === 'fb_post' ? 'fb_post' : 'ig_reel')
    setCaptionField('media', fields.seconds > 0 ? `Video, ${fields.seconds} s, vertical` : 'Video, vertical')
    openTool('caption')
  }

  const b = result?.brief
  const details: [string, unknown][] = b
    ? [
        ['Subject', b.subject],
        ['Setting', b.setting],
        ['People', b.people],
        ['Style', b.style],
        ['Lighting', b.lighting],
        ['Palette', b.palette],
        ['Pacing', b.pacing]
      ]
    : []

  return (
    <div style={{ maxWidth: 900, margin: '0 auto', padding: '22px 34px 60px' }}>
      <ScreenBackdrop video="tutorial" />
      <div
        style={{ font: "700 13px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer', marginBottom: 14 }}
        onClick={goCreate}
      >
        ← Create
      </div>
      <div style={{ marginBottom: 20 }}>
        <div style={{ font: "700 30px 'Kalam'", color: 'var(--ink)' }}>Video Brief</div>
        <div style={{ font: "600 14px 'Quicksand'", color: 'var(--ink-muted)', marginTop: 4 }}>
          Give it a topic and it plans the video: the hook, a shot list, on-screen text, and a prompt you can paste
          into a text-to-video generator. It is shown real top-performing reels from your niche as examples.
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
        <div>
          <label style={label}>Topic</label>
          <input
            type="text"
            value={fields.topic}
            onChange={(e) => setField('topic', e.target.value)}
            placeholder="e.g. new winter menu, hot chocolate"
            style={textInput}
          />
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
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
          <div style={{ flex: '1 1 200px' }}>
            <label style={label}>Format</label>
            <select
              value={fields.contentType}
              onChange={(e) => setField('contentType', e.target.value as VideoFields['contentType'])}
              style={select}
            >
              {KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.text}
                </option>
              ))}
            </select>
          </div>
          <div style={{ flex: '0 1 130px' }}>
            <label style={label}>Length (s)</label>
            <input
              type="number"
              min={0}
              max={180}
              value={fields.seconds || ''}
              onChange={(e) => setField('seconds', Math.max(0, Number(e.target.value) || 0))}
              placeholder="any"
              style={textInput}
            />
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
          <div
            style={{ ...primaryButton, padding: '11px 26px', display: 'inline-block', opacity: loading ? 0.6 : 1 }}
            onClick={loading ? undefined : handleGenerate}
          >
            {loading ? 'Planning…' : 'Plan the video'}
          </div>
          <div style={{ font: "600 12.5px 'Quicksand'", color: 'var(--ink-muted)' }}>
            Runs on your own Modal GPU (Settings › Video Brief GPU). About 20 seconds, or 2 minutes when the GPU
            has gone to sleep.
          </div>
        </div>
        {error && <div style={{ font: "700 12.5px 'Quicksand'", color: '#a34a3a' }}>{error}</div>}
      </div>

      {result && b && (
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
            gap: 14
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
            <div style={{ ...eyebrow, marginBottom: 0 }}>Your video brief</div>
            <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
              <div
                style={{ font: "700 12.5px 'Quicksand'", color: 'var(--ink-muted)', cursor: 'pointer' }}
                onClick={() => void copy('all', JSON.stringify(b, null, 2))}
              >
                {copied === 'all' ? 'Copied ✓' : 'Copy as JSON'}
              </div>
              <div
                style={{ font: "700 12.5px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer' }}
                onClick={writeCaption}
              >
                Write the caption →
              </div>
              <SaveButton
                libraryId={result.libraryId}
                tool="Video"
                title={fields.topic.trim().slice(0, 60) || 'Video brief'}
                subtitle={`Video brief · ${fields.niche}`}
                content={JSON.stringify(b, null, 2)}
              />
            </div>
          </div>

          <div style={card}>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <div style={eyebrow}>Text-to-video prompt</div>
              <div
                style={{ font: "700 12px 'Quicksand'", color: 'var(--ink-muted)', cursor: 'pointer' }}
                onClick={() => void copy('prompt', asText(b.prompt))}
              >
                {copied === 'prompt' ? 'Copied ✓' : 'Copy'}
              </div>
            </div>
            <div style={body}>{asText(b.prompt)}</div>
            {b.negative_prompt && (
              <div style={{ ...body, marginTop: 8, color: 'var(--ink-muted)', fontSize: 13 }}>
                <b>Avoid:</b> {asText(b.negative_prompt)}
              </div>
            )}
          </div>

          {b.hook && (
            <div style={card}>
              <div style={eyebrow}>Hook (first 2 seconds)</div>
              <div style={body}>{asText(b.hook)}</div>
            </div>
          )}

          {Array.isArray(b.shots) && b.shots.length > 0 && (
            <div style={card}>
              <div style={eyebrow}>Shot list</div>
              {b.shots.map((s, i) => {
                const { time, text } = shotLine(s)
                return (
                  <div key={i} style={{ ...body, display: 'flex', gap: 12 }}>
                    <span style={{ minWidth: 58, color: 'var(--accent)', fontWeight: 700 }}>{time || `#${i + 1}`}</span>
                    <span>{text}</span>
                  </div>
                )
              })}
            </div>
          )}

          {Array.isArray(b.on_screen_text) && b.on_screen_text.length > 0 && (
            <div style={card}>
              <div style={eyebrow}>On-screen text</div>
              <div style={body}>{b.on_screen_text.map((t) => `“${asText(t)}”`).join('   ')}</div>
            </div>
          )}

          <div style={{ ...card, display: 'grid', gridTemplateColumns: '110px 1fr', rowGap: 6 }}>
            {details
              .filter(([, v]) => asText(v))
              .map(([k, v]) => (
                <div key={k} style={{ display: 'contents' }}>
                  <div style={{ ...body, fontWeight: 700, color: 'var(--ink)' }}>{k}</div>
                  <div style={body}>{asText(v)}</div>
                </div>
              ))}
          </div>

          <div style={{ font: "600 12px 'Quicksand'", color: 'var(--ink-faint)' }}>
            {result.allChecksMet
              ? `Passed every format check (${result.candidatesPassing} of ${result.candidates} drafts did).`
              : 'No draft passed every format check; this is the closest. Try again for another set.'}{' '}
            Modelled on: {result.examples.join(' / ')}. {result.seconds}s.
          </div>
        </div>
      )}
    </div>
  )
}
