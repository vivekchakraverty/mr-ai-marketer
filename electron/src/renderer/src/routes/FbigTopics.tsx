import { useEffect, useState } from 'react'
import { suggestFbigTopics, type FbigTopicRow, type FbigTopicsResponse } from '../api/client'
import { useAppStore } from '../state/store'
import type { CaptionFields } from '../state/types'
import ScreenBackdrop from '../components/ScreenBackdrop'
import { label, select } from '../styles/styleKit'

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

const FORMATS: { value: string; text: string }[] = [
  { value: '', text: 'Any format' },
  { value: 'ig_post', text: 'Instagram post' },
  { value: 'ig_reel', text: 'Instagram Reel' },
  { value: 'fb_post', text: 'Facebook post' },
  { value: 'fb_ad', text: 'Facebook/Instagram ad' }
]
const FORMAT_NAME: Record<string, string> = Object.fromEntries(FORMATS.map((f) => [f.value, f.text]))

const card = {
  background: 'var(--surface)',
  border: '2.5px solid var(--border)',
  borderRadius: 20,
  padding: 18,
  boxShadow: 'var(--shadow-md)'
} as const
const sectionHead = {
  font: "700 11px 'Quicksand'",
  letterSpacing: '.14em',
  textTransform: 'uppercase',
  color: 'var(--accent)',
  marginBottom: 10
} as const
const small = { font: "600 12px 'Quicksand'", color: 'var(--ink-muted)' } as const
const link = { font: "700 12.5px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer' } as const

function sentence(t: string): string {
  return t.charAt(0).toUpperCase() + t.slice(1)
}

function signed(n: number): string {
  return `${n > 0 ? '+' : ''}${n.toFixed(1)}`
}

/** A bar for the lift with its 90% interval, on a fixed ±15-point scale centred on "no change". */
function LiftBar({ r }: { r: FbigTopicRow }): React.JSX.Element {
  const span = 15
  const x = (v: number): number => 50 + (Math.max(-span, Math.min(span, v)) / span) * 50
  const good = r.lo > 0
  const bad = r.hi < 0
  const color = good ? '#3f8f5a' : bad ? '#b0533f' : 'var(--ink-faint)'
  return (
    <div style={{ position: 'relative', height: 14, width: 150, flexShrink: 0 }}>
      <div style={{ position: 'absolute', left: '50%', top: 0, bottom: 0, width: 1.5, background: 'var(--border)' }} />
      <div
        style={{
          position: 'absolute',
          top: 6,
          height: 2,
          left: `${x(r.lo)}%`,
          width: `${Math.max(1, x(r.hi) - x(r.lo))}%`,
          background: color,
          opacity: 0.45
        }}
      />
      <div
        style={{
          position: 'absolute',
          top: 2,
          width: 10,
          height: 10,
          borderRadius: '50%',
          left: `calc(${x(r.lift)}% - 5px)`,
          background: color
        }}
      />
    </div>
  )
}

function Evidence({ r, fmt }: { r: FbigTopicRow; fmt: string }): React.JSX.Element {
  return (
    <div style={small}>
      <b style={{ color: 'var(--ink-body)' }}>{signed(r.lift)} pts</b> (90%: {signed(r.lo)} to {signed(r.hi)}) ·{' '}
      {r.posts} posts, {r.accounts} accounts
      {fmt &&
        (r.formatLift !== null
          ? ` · as ${FORMAT_NAME[fmt].replace(/^Facebook\/Instagram /, '')}s: ${signed(r.formatLift)}`
          : ` · too few ${FORMAT_NAME[fmt].replace(/^Facebook\/Instagram /, '')}s to say`)}
    </div>
  )
}

export default function FbigTopics(): React.JSX.Element {
  const goCreate = useAppStore((s) => s.goCreate)
  const openTool = useAppStore((s) => s.openTool)
  const setVideoField = useAppStore((s) => s.setVideoField)
  const setCaptionField = useAppStore((s) => s.setCaptionField)
  const [niche, setNiche] = useState('Small-business promotions')
  const [fmt, setFmt] = useState('')
  const [data, setData] = useState<FbigTopicsResponse | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [showAll, setShowAll] = useState(false)

  useEffect(() => {
    let live = true
    setLoading(true)
    setError('')
    suggestFbigTopics(niche, fmt)
      .then((d) => live && setData(d))
      .catch((e) => live && setError(e instanceof Error ? e.message : String(e)))
      .finally(() => live && setLoading(false))
    return () => {
      live = false
    }
  }, [niche, fmt])

  function toBrief(topic: string): void {
    setVideoField('topic', topic)
    setVideoField('niche', niche)
    if (fmt && fmt !== 'ig_post') setVideoField('contentType', fmt as never)
    openTool('video')
  }

  function toCaption(topic: string): void {
    setCaptionField('topic', topic)
    setCaptionField('niche', niche)
    if (fmt) setCaptionField('contentType', fmt as CaptionFields['contentType'])
    openTool('caption')
  }

  const ordered = data ? data.topics : []
  const winners = ordered.filter((t) => t.lift > 0)
  const shown = showAll ? winners : winners.slice(0, 12)
  const losers = data ? [...data.topics, ...data.angles].filter((t) => t.hi < 0).sort((a, b) => a.lift - b.lift) : []

  return (
    <div style={{ maxWidth: 920, margin: '0 auto', padding: '22px 34px 60px' }}>
      <ScreenBackdrop video="social" />
      <div
        style={{ font: "700 13px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer', marginBottom: 14 }}
        onClick={goCreate}
      >
        ← Create
      </div>
      <div style={{ marginBottom: 20 }}>
        <div style={{ font: "700 30px 'Kalam'", color: 'var(--ink)' }}>FB + IG Topic Ideas</div>
        <div style={{ font: "600 14px 'Quicksand'", color: 'var(--ink-muted)', marginTop: 4 }}>
          What to post about, from thousands of real Facebook and Instagram posts in your niche. Each idea is scored by
          how much better accounts did when they posted it than they usually do, so big accounts don&apos;t skew it.
        </div>
      </div>

      <div style={{ ...card, display: 'flex', gap: 12, flexWrap: 'wrap' }}>
        <div style={{ flex: '1 1 240px' }}>
          <label style={label}>Niche</label>
          <select value={niche} onChange={(e) => setNiche(e.target.value)} style={select}>
            {NICHES.map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </div>
        <div style={{ flex: '1 1 200px' }}>
          <label style={label}>Format</label>
          <select value={fmt} onChange={(e) => setFmt(e.target.value)} style={select}>
            {FORMATS.map((f) => (
              <option key={f.value} value={f.value}>
                {f.text}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading && !data && <div style={{ ...small, marginTop: 16 }}>Loading the topic data…</div>}
      {error && <div style={{ font: "700 12.5px 'Quicksand'", color: '#a34a3a', marginTop: 16 }}>{error}</div>}

      {data && !error && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18, marginTop: 18, opacity: loading ? 0.6 : 1 }}>
          <div style={small}>
            From {data.posts.toLocaleString()} posts by {data.accounts.toLocaleString()} accounts, posted{' '}
            {data.window[0]} to {data.window[1]}. Points are percentile points: +5 means accounts did 5 points better
            than their own usual. The dot is the estimate, the line its 90% range; green means the whole range is
            above zero.
          </div>

          <div style={card}>
            <div style={sectionHead}>Angles that work</div>
            {data.weak.angles && (
              <div style={{ ...small, marginBottom: 10 }}>
                In this niche the angle ranking doesn&apos;t hold up when the accounts are split in half, so read it as
                a rough guide.
              </div>
            )}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {data.angles
                .filter((a) => a.lift > 0)
                .slice(0, 6)
                .map((a) => (
                  <div key={a.angle} style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                    <LiftBar r={a} />
                    <div style={{ flex: 1 }}>
                      <div style={{ font: "700 14px 'Quicksand'", color: 'var(--ink)' }}>{a.label}</div>
                      <Evidence r={a} fmt={fmt} />
                    </div>
                  </div>
                ))}
            </div>
          </div>

          <div style={card}>
            <div style={sectionHead}>Topics</div>
            {data.weak.topics && (
              <div style={{ ...small, marginBottom: 10 }}>
                In this niche the topic ranking doesn&apos;t hold up when the accounts are split in half: treat these
                as topics that are common and doing at least as well as usual, not as a firm order.
              </div>
            )}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              {shown.map((t) => (
                <div key={t.topic} style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                  <LiftBar r={t} />
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ font: "700 14px 'Quicksand'", color: 'var(--ink)' }}>
                      {sentence(t.topic)}
                    </div>
                    {t.variants.length > 0 && (
                      <div style={{ ...small, color: 'var(--ink-faint)' }}>also: {t.variants.join(' · ')}</div>
                    )}
                    <Evidence r={t} fmt={fmt} />
                    <div style={{ ...small, color: 'var(--ink-faint)' }}>Usually posted as: {t.angleLabels.join('; ')}</div>
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'flex-end' }}>
                    <div style={link} onClick={() => toBrief(t.topic)}>
                      Video brief →
                    </div>
                    <div style={link} onClick={() => toCaption(t.topic)}>
                      Caption →
                    </div>
                  </div>
                </div>
              ))}
              {winners.length === 0 && (
                <div style={small}>No topic in this niche did better than usual with enough accounts behind it.</div>
              )}
            </div>
            {winners.length > 12 && (
              <div style={{ ...link, marginTop: 12 }} onClick={() => setShowAll(!showAll)}>
                {showAll ? 'Show fewer' : `Show all ${winners.length}`}
              </div>
            )}
          </div>

          {losers.length > 0 && (
            <div style={card}>
              <div style={sectionHead}>What underperformed</div>
              <div style={{ ...small, marginBottom: 10 }}>
                Accounts did worse than their own usual with these, and the whole 90% range is below zero.
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {losers.slice(0, 6).map((t) => (
                  <div key={'topic' in t ? t.topic : t.angle} style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                    <LiftBar r={t} />
                    <div style={{ flex: 1 }}>
                      <div style={{ font: "700 13.5px 'Quicksand'", color: 'var(--ink)' }}>
                        {'topic' in t ? sentence(t.topic) : t.label}
                      </div>
                      <Evidence r={t} fmt={fmt} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
          <div style={{ ...small, color: 'var(--ink-faint)' }}>Data built {data.builtAt}.</div>
        </div>
      )}
    </div>
  )
}
