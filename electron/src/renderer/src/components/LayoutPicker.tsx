import { useMemo, useState } from 'react'
import type { EvidenceGrade, WebsiteLayout, WebsiteLayoutCatalog, WebsiteSectionKind } from '../api/client'
import { chip } from '../styles/styleKit'

/**
 * The layout picker for Website Builder: 24 research-based presets plus Custom.
 *
 * Each card draws its layout as a tiny wireframe, so the difference between "hero with a form,
 * then logos" and "centered hero, then aligned rows" is visible without reading. Below the
 * grid, the research behind every layout is one click away, with each finding's evidence
 * grade shown — "practice" rules are labelled as such, not passed off as proven.
 */

export const CUSTOM_LAYOUT = 'custom'

export const EVIDENCE_STYLE: Record<EvidenceGrade, { label: string; color: string; bg: string }> = {
  strong: { label: 'Strong evidence', color: '#1f6b45', bg: '#dff3e6' },
  moderate: { label: 'Moderate evidence', color: '#7a5a12', bg: '#fbeccb' },
  practice: { label: 'Best practice', color: '#55607a', bg: '#e6e9f2' }
}

export function EvidenceBadge({ grade }: { grade: EvidenceGrade }): React.JSX.Element {
  const s = EVIDENCE_STYLE[grade]
  return (
    <span
      style={{
        font: "700 10.5px 'Quicksand'",
        letterSpacing: '.04em',
        textTransform: 'uppercase',
        color: s.color,
        background: s.bg,
        borderRadius: 999,
        padding: '2px 8px',
        whiteSpace: 'nowrap'
      }}
    >
      {s.label}
    </span>
  )
}

const INK = '#9aa3b5'
const ACCENT = 'var(--tool-website)'

function bar(width: string, height = 2, color = INK, extra: React.CSSProperties = {}): React.JSX.Element {
  return <div style={{ width, height, background: color, borderRadius: 1, ...extra }} />
}

/** One section of a wireframe thumbnail. Heights are in px of a ~96px-wide card. */
function WireSection({ kind, variant }: { kind: WebsiteSectionKind; variant: string }): React.JSX.Element {
  const row = { display: 'flex', gap: 3, alignItems: 'center' } as const
  const box = (flex = 1, h = 8, color = '#dde2ec'): React.JSX.Element => (
    <div style={{ flex, height: h, background: color, borderRadius: 2 }} />
  )
  switch (kind) {
    case 'navbar':
      return (
        <div style={{ ...row, justifyContent: 'space-between', padding: '2px 0' }}>
          {bar('14px', 3, '#5b6476')}
          <div style={row}>
            {bar('8px')}
            {bar('8px')}
            {bar('8px')}
            {bar('10px', 4, ACCENT)}
          </div>
        </div>
      )
    case 'hero': {
      const left = (
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 2 }}>
          {bar('90%', 4, '#5b6476')}
          {bar('70%')}
          {bar('40%', 5, ACCENT, { marginTop: 2 })}
        </div>
      )
      if (variant === 'centered' || variant === 'waitlist') {
        return (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2, padding: '5px 0' }}>
            {bar('70%', 4, '#5b6476')}
            {bar('50%')}
            {variant === 'waitlist' ? (
              <div style={row}>
                {bar('26px', 5, '#dde2ec')}
                {bar('12px', 5, ACCENT)}
              </div>
            ) : (
              bar('24px', 5, ACCENT, { marginTop: 1 })
            )}
          </div>
        )
      }
      const right =
        variant === 'form' || variant === 'event' ? (
          <div style={{ flex: 0.8, border: `1px solid ${INK}`, borderRadius: 2, padding: 2, display: 'flex', flexDirection: 'column', gap: 2 }}>
            {bar('100%', 3, '#dde2ec')}
            {bar('100%', 3, '#dde2ec')}
            {bar('100%', 3, ACCENT)}
          </div>
        ) : variant === 'app' ? (
          <div style={{ flex: 0.4, height: 20, border: `1.5px solid ${INK}`, borderRadius: 3 }} />
        ) : (
          box(0.8, 20)
        )
      return (
        <div style={{ ...row, padding: '4px 0' }}>
          {left}
          {right}
        </div>
      )
    }
    case 'logos':
      return <div style={{ ...row, justifyContent: 'space-between' }}>{[0, 1, 2, 3, 4].map((i) => <div key={i}>{bar('10px', 2)}</div>)}</div>
    case 'features':
      if (variant === 'aligned') {
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            {[0, 1].map((i) => (
              <div key={i} style={row}>
                {box(0.35, 7)}
                <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                  {bar('60%', 2, '#5b6476')}
                  {bar('85%')}
                </div>
              </div>
            ))}
          </div>
        )
      }
      if (variant === 'checklist') {
        return (
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 2 }}>
            {[0, 1, 2, 3].map((i) => (
              <div key={i} style={row}>
                {bar('3px', 3, ACCENT)}
                {bar('70%')}
              </div>
            ))}
          </div>
        )
      }
      return <div style={row}>{[0, 1, 2, 3].map((i) => <div key={i} style={{ flex: 1 }}>{box(1, 9)}</div>)}</div>
    case 'services':
    case 'team':
    case 'gallery':
      return (
        <div style={{ display: 'grid', gridTemplateColumns: kind === 'gallery' ? '1fr 1fr 1fr' : '1fr 1fr 1fr', gap: 2 }}>
          {[0, 1, 2].map((i) => (
            <div key={i} style={{ height: kind === 'gallery' ? 10 : 8, background: kind === 'team' ? 'transparent' : '#dde2ec', borderRadius: kind === 'team' ? '50%' : 2, border: kind === 'team' ? `1px solid ${INK}` : 'none', width: kind === 'team' ? 8 : 'auto', justifySelf: 'center' }} />
          ))}
        </div>
      )
    case 'steps':
      return (
        <div style={{ ...row, justifyContent: 'space-between' }}>
          {[1, 2, 3].map((i) => (
            <div key={i} style={{ width: 6, height: 6, borderRadius: '50%', background: ACCENT }} />
          ))}
        </div>
      )
    case 'stats':
      return <div style={{ ...row, justifyContent: 'space-around' }}>{[0, 1, 2].map((i) => <div key={i}>{bar('12px', 4, '#5b6476')}</div>)}</div>
    case 'testimonials':
      return variant === 'single' ? (
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
          {bar('70%', 2)}
          {bar('55%', 2)}
          {bar('20%', 2, '#5b6476')}
        </div>
      ) : (
        <div style={row}>
          {[0, 1, 2].map((i) => (
            <div key={i} style={{ flex: 1, border: `1px solid ${INK}`, borderRadius: 2, height: 9 }} />
          ))}
        </div>
      )
    case 'pricing':
      return variant === 'single' ? (
        <div style={{ display: 'flex', justifyContent: 'center' }}>
          <div style={{ width: '45%', height: 14, border: `1.5px solid ${ACCENT}`, borderRadius: 2 }} />
        </div>
      ) : (
        <div style={row}>
          {[0, 1, 2].map((i) => (
            <div key={i} style={{ flex: 1, height: 14, border: `1.5px solid ${i === 1 ? ACCENT : INK}`, borderRadius: 2 }} />
          ))}
        </div>
      )
    case 'comparison':
    case 'menu':
      return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {[0, 1, 2].map((i) => (
            <div key={i} style={{ ...row, justifyContent: 'space-between' }}>
              {bar('45%')}
              {bar('15%', 2, kind === 'menu' ? '#5b6476' : ACCENT)}
            </div>
          ))}
        </div>
      )
    case 'faq':
      return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {[0, 1, 2].map((i) => (
            <div key={i} style={{ height: 4, border: `1px solid ${INK}`, borderRadius: 1 }} />
          ))}
        </div>
      )
    case 'cta':
      return (
        <div style={{ ...row, justifyContent: 'center', background: '#eef0f5', borderRadius: 2, padding: '3px 0' }}>
          {bar('30%')}
          {bar('14px', 5, ACCENT)}
        </div>
      )
    case 'contact':
      return (
        <div style={row}>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 2 }}>
            {bar('70%', 3, '#5b6476')}
            {bar('80%')}
          </div>
          <div style={{ flex: 0.8, display: 'flex', flexDirection: 'column', gap: 2 }}>
            {variant === 'visit' ? box(1, 11) : [0, 1, 2].map((i) => <div key={i}>{bar('100%', 3, i === 2 ? ACCENT : '#dde2ec')}</div>)}
          </div>
        </div>
      )
    case 'about':
      return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {bar('40%', 3, '#5b6476')}
          {bar('90%')}
          {bar('80%')}
        </div>
      )
    case 'footer':
      return (
        <div style={{ ...row, justifyContent: 'space-between', background: '#eef0f5', borderRadius: 2, padding: 3 }}>
          {bar('14px', 3, '#5b6476')}
          {bar('10px')}
          {bar('10px')}
          {bar('10px')}
        </div>
      )
    default:
      return bar('100%', 6, '#dde2ec')
  }
}

export function LayoutWireframe({ sections }: { sections: WebsiteLayout['sections'] }): React.JSX.Element {
  return (
    <div
      style={{
        background: '#fff',
        border: '1.5px solid var(--border-tint-2)',
        borderRadius: 8,
        padding: 6,
        display: 'flex',
        flexDirection: 'column',
        gap: 4,
        height: 150,
        overflow: 'hidden'
      }}
    >
      {sections.map((s, i) => (
        <WireSection key={i} kind={s.kind} variant={s.variant} />
      ))}
    </div>
  )
}

interface Props {
  catalog: WebsiteLayoutCatalog
  value: string
  onChange: (layoutId: string) => void
}

export default function LayoutPicker({ catalog, value, onChange }: Props): React.JSX.Element {
  const categories = useMemo(() => ['All', ...Array.from(new Set(catalog.layouts.map((l) => l.category)))], [catalog])
  const [category, setCategory] = useState('All')
  const [showResearch, setShowResearch] = useState(false)
  const shown = catalog.layouts.filter((l) => category === 'All' || l.category === category)
  const selected = catalog.layouts.find((l) => l.id === value)

  const cardStyle = (on: boolean): React.CSSProperties => ({
    border: `2.5px solid ${on ? 'var(--accent)' : 'var(--border-tint-2)'}`,
    borderRadius: 14,
    padding: 10,
    cursor: 'pointer',
    background: on ? 'var(--surface-tint)' : 'var(--surface)',
    display: 'flex',
    flexDirection: 'column',
    gap: 8
  })

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {categories.map((c) => (
          <div key={c} style={{ ...chip(c === category), cursor: 'pointer' }} onClick={() => setCategory(c)}>
            {c}
          </div>
        ))}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 12 }}>
        <div
          style={{ ...cardStyle(value === CUSTOM_LAYOUT), justifyContent: 'space-between' }}
          onClick={() => onChange(CUSTOM_LAYOUT)}
          data-layout="custom"
        >
          <div
            style={{
              height: 150,
              border: '2px dashed var(--border-tint-2)',
              borderRadius: 8,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              font: "700 28px 'Quicksand'",
              color: 'var(--ink-faint)'
            }}
          >
            +
          </div>
          <div>
            <div style={{ font: "700 13px 'Quicksand'", color: 'var(--ink)' }}>Custom layout</div>
            <div style={{ font: "600 11.5px 'Quicksand'", color: 'var(--ink-muted)', marginTop: 2 }}>
              The model proposes sections from your brief; add, remove, reorder and pick each section's style.
              Checked against the research as you go.
            </div>
          </div>
        </div>
        {shown.map((l) => (
          <div key={l.id} style={cardStyle(value === l.id)} onClick={() => onChange(l.id)} data-layout={l.id}>
            <LayoutWireframe sections={l.sections} />
            <div>
              <div style={{ font: "700 13px 'Quicksand'", color: 'var(--ink)' }}>{l.name}</div>
              <div style={{ font: "600 11.5px 'Quicksand'", color: 'var(--ink-muted)', marginTop: 2 }}>{l.bestFor}</div>
            </div>
          </div>
        ))}
      </div>
      {selected && (
        <div style={{ font: "600 13px 'Quicksand'", color: 'var(--ink-body)' }}>
          <b>{selected.name}:</b> {selected.why}
        </div>
      )}
      <div
        style={{ font: "700 12.5px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer' }}
        onClick={() => setShowResearch((v) => !v)}
      >
        {showResearch ? '▾' : '▸'} The research behind these layouts ({catalog.rules.length} findings)
      </div>
      {showResearch && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {catalog.rules.map((r) => (
            <div key={r.id} style={{ borderLeft: '3px solid var(--border-tint-2)', paddingLeft: 10 }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <div style={{ font: "700 13px 'Quicksand'", color: 'var(--ink)' }}>{r.title}</div>
                <EvidenceBadge grade={r.evidence} />
              </div>
              <div style={{ font: "600 12.5px 'Quicksand'", color: 'var(--ink-muted)', marginTop: 3 }}>{r.finding}</div>
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 3 }}>
                {r.sources.map((s) => (
                  <span
                    key={s.url}
                    style={{ font: "700 11.5px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer' }}
                    onClick={() => void window.api.openExternal(s.url)}
                  >
                    {s.label} ↗
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
