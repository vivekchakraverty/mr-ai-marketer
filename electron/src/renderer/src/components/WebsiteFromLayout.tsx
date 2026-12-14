import { useEffect, useRef, useState } from 'react'
import {
  getWebsiteLayouts,
  normalizeWebsitePlan,
  planWebsite,
  reviseWebsiteSection,
  saveWebsite,
  writeWebsiteSection,
  type WebsiteLayoutCatalog,
  type WebsitePlan,
  type WebsiteSaveResult,
  type WebsiteSectionKind,
  type WebsiteSectionPlan
} from '../api/client'
import { refreshLibrary } from '../state/actions'
import { useAppStore } from '../state/store'
import type { WebsiteFields } from '../state/types'
import BrandVoiceSelect from './BrandVoiceSelect'
import DeploySpaceButton from './DeploySpaceButton'
import LayoutPicker, { CUSTOM_LAYOUT, EvidenceBadge } from './LayoutPicker'
import WebsiteEditor, { type WebsiteEditorHandle } from './WebsiteEditor'
import { label, primaryButton, secondaryButtonSmall, select, textInput, textarea } from '../styles/styleKit'

const KIND_NAMES: Record<WebsiteSectionKind, string> = {
  navbar: 'Navigation bar',
  hero: 'Hero',
  features: 'Features',
  services: 'Services',
  about: 'About',
  stats: 'Stats',
  testimonials: 'Testimonials',
  pricing: 'Pricing',
  faq: 'FAQ',
  cta: 'Call to action',
  contact: 'Contact form',
  footer: 'Footer',
  logos: 'Client logos',
  steps: 'How it works',
  gallery: 'Gallery',
  team: 'Team',
  comparison: 'Comparison table',
  menu: 'Menu'
}

// How each section variant reads in the outline's style picker. "kind:variant" entries win
// where one variant name means different things in different sections.
const VARIANT_NAMES: Record<string, string> = {
  'contact:form': 'Message form',
  'hero:form': 'With a lead form',
  split: 'Text left, visual right',
  centered: 'Centered',
  form: 'With a lead form',
  app: 'App store buttons',
  product: 'Product with price',
  event: 'Event with date',
  waitlist: 'Email sign-up',
  local: 'Local business (call + quote)',
  grid: 'Card grid',
  aligned: 'Aligned rows',
  checklist: 'Checklist',
  cards: 'Cards',
  single: 'Single',
  booking: 'Booking request',
  visit: 'Address and hours',
  band: 'Button band',
  email: 'Email sign-up'
}

// Kinds whose `items` are a list the model writes one card per entry for.
const LIST_KINDS: WebsiteSectionKind[] = [
  'features',
  'services',
  'stats',
  'testimonials',
  'pricing',
  'faq',
  'logos',
  'steps',
  'gallery',
  'team',
  'comparison',
  'menu'
]

type Stage = 'brief' | 'plan' | 'build'

interface Progress {
  done: number
  total: number
  current: string
  calls: number
  seconds: number
  placeholders: number
}

const card = {
  background: 'var(--surface)',
  border: '2.5px solid var(--border)',
  borderRadius: 20,
  padding: 18,
  boxShadow: 'var(--shadow-md)',
  display: 'flex',
  flexDirection: 'column',
  gap: 14
} as const

const hint = { font: "600 12.5px 'Quicksand'", color: 'var(--ink-muted)' } as const
const errorText = { font: "700 12.5px 'Quicksand'", color: '#a34a3a' } as const

function sectionLabel(s: WebsiteSectionPlan): string {
  const name = KIND_NAMES[s.kind] ?? s.kind
  return s.parts > 1 ? `${name} (part ${s.part} of ${s.parts})` : name
}

export default function WebsiteFromLayout(): React.JSX.Element {
  const f = useAppStore((s) => s.fields.website)
  const setField = useAppStore((s) => s.setWebsiteField)

  const [stage, setStage] = useState<Stage>('brief')
  const [plan, setPlan] = useState<WebsitePlan | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [progress, setProgress] = useState<Progress | null>(null)
  // Where a stopped build resumes from: sections before this index are already on the page.
  const [resumeAt, setResumeAt] = useState(0)
  const [selected, setSelected] = useState<string | null>(null)
  const [instruction, setInstruction] = useState('')
  const [revising, setRevising] = useState(false)
  const [saved, setSaved] = useState<WebsiteSaveResult | null>(null)
  const [newKind, setNewKind] = useState<WebsiteSectionKind>('features')

  // The ZeroGPU Space this runs on, from Settings. null until Settings has been read.
  const [spaceId, setSpaceId] = useState<string | null>(null)
  const [spaceReady, setSpaceReady] = useState(false)
  // True while a one-click deploy is uploading or the Space is still building.
  const [spaceBusy, setSpaceBusy] = useState(false)

  const [catalog, setCatalog] = useState<WebsiteLayoutCatalog | null>(null)
  const [layoutsError, setLayoutsError] = useState('')

  const editor = useRef<WebsiteEditorHandle>(null)
  const alive = useRef(true)
  useEffect(() => {
    // Set here, not only in useRef: React's StrictMode runs the cleanup below once before the
    // real mount, which would otherwise leave this false for good.
    alive.current = true
    void window.api.settings.getAll().then((s) => alive.current && setSpaceId(s.writerSpaces.websiteBuilder.trim()))
    void getWebsiteLayouts()
      .then((c) => alive.current && setCatalog(c))
      .catch((err) => alive.current && setLayoutsError(`Couldn't load the layouts: ${err instanceof Error ? err.message : String(err)}`))
    return () => {
      alive.current = false
    }
  }, [])

  // Re-check the outline against the research rules whenever its shape changes — which
  // sections, in what order, in which style. Only the warnings are taken from the answer, so
  // typing in a heading never round-trips. This is what makes the custom layout safe to build.
  const shape = plan?.sections.map((x) => `${x.kind}:${x.variant}:${x.continued ? 1 : 0}`).join('|') ?? ''
  useEffect(() => {
    if (!plan || stage !== 'plan') return
    const t = setTimeout(() => {
      void normalizeWebsitePlan(plan)
        .then((checked) => alive.current && setPlan((p) => (p ? { ...p, warnings: checked.warnings } : p)))
        .catch(() => {})
    }, 350)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shape, stage])

  function rememberSpace(id: string): void {
    setSpaceId(id)
    void window.api.settings.setAll({ writerSpaces: { websiteBuilder: id } })
  }

  async function handlePlan(): Promise<void> {
    if (!f.description.trim()) return
    setBusy(true)
    setError('')
    try {
      setPlan(await planWebsite(f))
      setStage('plan')
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  function updateSection(id: string, patch: Partial<WebsiteSectionPlan>): void {
    setPlan((p) => (p ? { ...p, sections: p.sections.map((s) => (s.id === id ? { ...s, ...patch } : s)) } : p))
  }

  function moveSection(index: number, delta: number): void {
    setPlan((p) => {
      if (!p) return p
      const next = [...p.sections]
      const target = index + delta
      if (target < 0 || target >= next.length) return p
      ;[next[index], next[target]] = [next[target], next[index]]
      return { ...p, sections: next }
    })
  }

  function removeSection(id: string): void {
    setPlan((p) => (p ? { ...p, sections: p.sections.filter((s) => s.id !== id) } : p))
  }

  function addSection(): void {
    setPlan((p) =>
      p
        ? {
            ...p,
            sections: [
              ...p.sections.filter((s) => s.kind !== 'footer'),
              {
                id: `new-${Date.now()}`,
                kind: newKind,
                variant: '',
                heading: '',
                notes: '',
                items: [],
                part: 1,
                parts: 1,
                continued: false
              },
              ...p.sections.filter((s) => s.kind === 'footer')
            ]
          }
        : p
    )
  }

  /**
   * Write the page one section at a time — one ZeroGPU call each (two if a section has to be
   * retried smaller). Sequential on purpose: the page fills in top to bottom, a quota or
   * network failure stops at one section instead of losing all of them, and Build resumes
   * from where it stopped.
   */
  async function build(from: number, current: WebsitePlan): Promise<void> {
    setBusy(true)
    setError('')
    setSaved(null)
    const total = current.sections.length
    let tally = progress && from > 0 ? progress : { done: 0, total, current: '', calls: 0, seconds: 0, placeholders: 0 }
    for (let i = from; i < total; i += 1) {
      const s = current.sections[i]
      tally = { ...tally, total, current: sectionLabel(s) }
      setProgress(tally)
      try {
        const res = await writeWebsiteSection(current, s.id)
        if (!alive.current) return
        editor.current?.appendSection(res.html)
        tally = {
          ...tally,
          done: i + 1,
          calls: tally.calls + res.calls,
          seconds: tally.seconds + res.seconds,
          placeholders: tally.placeholders + (res.complete ? 0 : 1)
        }
        setProgress(tally)
        setResumeAt(i + 1)
      } catch (err) {
        if (!alive.current) return
        setError(`Stopped at ${sectionLabel(s)}: ${err instanceof Error ? err.message : String(err)}`)
        setResumeAt(i)
        setBusy(false)
        return
      }
    }
    setProgress({ ...tally, current: '' })
    setBusy(false)
  }

  async function handleBuild(): Promise<void> {
    if (!plan) return
    setBusy(true)
    setError('')
    try {
      // Re-split on the backend: the user may have lengthened a list past one call's worth.
      const checked = await normalizeWebsitePlan(plan)
      setPlan(checked)
      setStage('build')
      setProgress(null)
      setResumeAt(0)
      // The editor mounts with the build stage; wait a frame so the handle exists.
      await new Promise((r) => requestAnimationFrame(() => r(null)))
      editor.current?.clear()
      await build(0, checked)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setBusy(false)
    }
  }

  async function handleRevise(): Promise<void> {
    if (!plan || !selected || !instruction.trim()) return
    const current = editor.current?.getSectionHtml(selected) ?? ''
    if (!current) return
    setRevising(true)
    setError('')
    try {
      const res = await reviseWebsiteSection(plan, selected, current, instruction)
      editor.current?.replaceSection(selected, res.html)
      setInstruction('')
      setSaved(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setRevising(false)
    }
  }

  async function handleSave(): Promise<void> {
    const page = editor.current?.getPage()
    if (!plan || !page?.html.trim()) return
    setBusy(true)
    setError('')
    try {
      setSaved(await saveWebsite(plan.siteName, page.html, page.css, plan.tagline))
      void refreshLibrary()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  function download(): void {
    if (!saved) return
    const url = URL.createObjectURL(new Blob([saved.document], { type: 'text/html' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'index.html'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  const selectedSection = plan?.sections.find((s) => s.id === selected) ?? null
  const building = busy && stage === 'build' && progress !== null && progress.current !== ''

  return (
    <div style={{ maxWidth: stage === 'build' ? 1280 : 900, margin: '0 auto', padding: '16px 34px 60px' }}>
      <div style={{ marginBottom: 20 }}>
        <div style={{ font: "700 30px 'Kalam'", color: 'var(--ink)' }}>Website Builder</div>
        <div style={{ font: "600 14px 'Quicksand'", color: 'var(--ink-muted)', marginTop: 4 }}>
          Describe the business, check the outline, and the page is written one section at a time on your ZeroGPU
          Space. Then drag, restyle, or rewrite any section with AI, and save a standalone page you can host anywhere.
        </div>
      </div>

      {stage === 'brief' && spaceId !== null && (
        <div style={{ ...card, marginBottom: 16, gap: 10 }}>
          {!spaceId || !spaceReady ? (
            <>
              <div style={{ font: "700 15px 'Quicksand'", color: 'var(--ink)' }}>
                {spaceId ? 'Your Website Builder Space' : 'First, set up the model (one click)'}
              </div>
              <div style={hint}>
                Website Builder runs on a ZeroGPU Space in your own Hugging Face account, built from the code that
                ships with this app. Hosting a ZeroGPU Space needs a Hugging Face PRO account; the GPU time comes
                out of your own daily ZeroGPU quota. The first start downloads the model and takes 5–10 minutes.
              </div>
            </>
          ) : null}
          <DeploySpaceButton
            spaceKey="website-builder"
            currentSpaceId={spaceId}
            onSpaceId={rememberSpace}
            onReady={() => setSpaceReady(true)}
            onStatus={(st) => setSpaceBusy(st === 'running' || st === 'building')}
            compact={Boolean(spaceId && spaceReady)}
          />
        </div>
      )}

      {stage === 'brief' && (
        <div style={card}>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            <div style={{ flex: '1 1 240px' }}>
              <label style={label}>Business name</label>
              <input
                type="text"
                value={f.businessName}
                onChange={(e) => setField('businessName', e.target.value)}
                placeholder="e.g. Tide Coffee Roasters"
                style={textInput}
              />
            </div>
            <div style={{ flex: '1 1 240px' }}>
              <label style={label}>Main call to action</label>
              <input
                type="text"
                value={f.goal}
                onChange={(e) => setField('goal', e.target.value)}
                placeholder="e.g. order a bag of beans"
                style={textInput}
              />
            </div>
          </div>
          <div>
            <label style={label}>What the business does</label>
            <textarea
              value={f.description}
              onChange={(e) => setField('description', e.target.value)}
              placeholder="e.g. Small-batch coffee roaster on the beach. Ships fresh beans weekly, runs a café with ocean views, and sells a subscription."
              style={{ ...textarea, minHeight: 90 }}
            />
          </div>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            <div style={{ flex: '1 1 240px' }}>
              <label style={label}>Who it's for</label>
              <input
                type="text"
                value={f.audience}
                onChange={(e) => setField('audience', e.target.value)}
                placeholder="e.g. surfers and remote workers"
                style={textInput}
              />
            </div>
            <div style={{ flex: '1 1 240px' }}>
              <label style={label}>Look and feel</label>
              <input
                type="text"
                value={f.style}
                onChange={(e) => setField('style', e.target.value)}
                placeholder="e.g. warm, playful, lots of white space"
                style={textInput}
              />
            </div>
          </div>
          <div>
            <label style={label}>Layout</label>
            {catalog ? (
              <LayoutPicker catalog={catalog} value={f.layoutId} onChange={(id) => setField('layoutId', id)} />
            ) : (
              <div style={layoutsError ? errorText : hint}>{layoutsError || 'Loading layouts…'}</div>
            )}
          </div>
          <BrandVoiceSelect
            value={f.brandVoiceId}
            onChange={(id) => setField('brandVoiceId', id as WebsiteFields['brandVoiceId'])}
            hint="The plan and copy are written in this brand's voice."
          />
          <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
            <div
              style={{
                ...primaryButton,
                padding: '11px 26px',
                display: 'inline-block',
                opacity: busy || !spaceId || spaceBusy ? 0.6 : 1
              }}
              onClick={busy || !f.description.trim() || !spaceId || spaceBusy ? undefined : handlePlan}
            >
              {busy ? 'Planning…' : f.layoutId === CUSTOM_LAYOUT ? 'Propose sections' : 'Plan the page'}
            </div>
            <div style={hint}>
              {!spaceId
                ? 'Set up the model above first.'
                : spaceBusy
                  ? 'Waiting for your Space to finish starting…'
                  : "One GPU call. You'll see the outline before anything is written."}
            </div>
          </div>
          {error && <div style={errorText}>{error}</div>}
        </div>
      )}

      {stage === 'plan' && plan && (
        <div style={card}>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div style={{ flex: '2 1 240px' }}>
              <label style={label}>Site name</label>
              <input
                type="text"
                value={plan.siteName}
                onChange={(e) => setPlan({ ...plan, siteName: e.target.value })}
                style={textInput}
              />
            </div>
            <div style={{ flex: '3 1 300px' }}>
              <label style={label}>Tagline</label>
              <input
                type="text"
                value={plan.tagline}
                onChange={(e) => setPlan({ ...plan, tagline: e.target.value })}
                style={textInput}
              />
            </div>
            <div style={{ flex: '1 1 140px' }}>
              <label style={label}>Colour</label>
              <input type="text" value={plan.color} readOnly style={{ ...textInput, opacity: 0.8 }} />
            </div>
          </div>

          <div
            style={{
              border: '2px solid var(--border-tint-2)',
              borderRadius: 14,
              padding: 12,
              display: 'flex',
              flexDirection: 'column',
              gap: 8
            }}
          >
            <div style={{ font: "700 13px 'Quicksand'", color: 'var(--ink)' }}>
              Layout check
              {plan.layoutId === CUSTOM_LAYOUT ? ' (custom layout)' : ''}
            </div>
            {plan.warnings.length === 0 ? (
              <div style={{ ...hint, color: '#2f7a4f' }}>
                This order follows every layout rule from the UX research. Edit freely; it re-checks as you go.
              </div>
            ) : (
              plan.warnings.map((w, i) => (
                <div key={`${w.rule}-${i}`} style={{ display: 'flex', gap: 8, alignItems: 'baseline', flexWrap: 'wrap' }}>
                  <EvidenceBadge grade={w.evidence} />
                  <div style={{ font: "600 12.5px 'Quicksand'", color: 'var(--ink-body)', flex: 1 }}>{w.message}</div>
                </div>
              ))
            )}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {plan.sections.map((s, i) => (
              <div
                key={s.id}
                style={{
                  border: '2px solid var(--border-tint-2)',
                  borderRadius: 14,
                  padding: 12,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 8
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <div style={{ font: "700 13px 'Quicksand'", color: 'var(--ink)', flex: 1 }}>
                    {i + 1}. {sectionLabel(s)}
                  </div>
                  {!s.continued && (catalog?.variants[s.kind]?.length ?? 0) > 0 && (
                    <select
                      value={s.variant}
                      onChange={(e) => updateSection(s.id, { variant: e.target.value })}
                      style={{ ...select, width: 210, padding: '6px 10px' }}
                      aria-label="Section style"
                    >
                      <option value="">Default style</option>
                      {catalog?.variants[s.kind]?.map((v) => (
                        <option key={v} value={v}>
                          {VARIANT_NAMES[`${s.kind}:${v}`] ?? VARIANT_NAMES[v] ?? v}
                        </option>
                      ))}
                    </select>
                  )}
                  <div style={secondaryButtonSmall} onClick={() => moveSection(i, -1)}>
                    ↑
                  </div>
                  <div style={secondaryButtonSmall} onClick={() => moveSection(i, 1)}>
                    ↓
                  </div>
                  <div style={secondaryButtonSmall} onClick={() => removeSection(s.id)}>
                    Remove
                  </div>
                </div>
                {!s.continued && (
                  <input
                    type="text"
                    value={s.heading}
                    onChange={(e) => updateSection(s.id, { heading: e.target.value })}
                    placeholder="Heading"
                    style={textInput}
                  />
                )}
                <input
                  type="text"
                  value={s.notes}
                  onChange={(e) => updateSection(s.id, { notes: e.target.value })}
                  placeholder="What this section must say"
                  style={textInput}
                />
                {LIST_KINDS.includes(s.kind) && (
                  <input
                    type="text"
                    value={s.items.join('; ')}
                    onChange={(e) =>
                      updateSection(s.id, {
                        items: e.target.value
                          .split(';')
                          .map((x) => x.trimStart())
                          .filter((x, idx, all) => x || idx === all.length - 1)
                      })
                    }
                    placeholder="Items, separated by semicolons"
                    style={textInput}
                  />
                )}
              </div>
            ))}
          </div>

          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <select
              value={newKind}
              onChange={(e) => setNewKind(e.target.value as WebsiteSectionKind)}
              style={{ ...select, width: 220 }}
            >
              {(Object.keys(KIND_NAMES) as WebsiteSectionKind[]).map((k) => (
                <option key={k} value={k}>
                  {KIND_NAMES[k]}
                </option>
              ))}
            </select>
            <div style={secondaryButtonSmall} onClick={addSection}>
              Add section
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
            <div
              style={{ ...primaryButton, padding: '11px 26px', display: 'inline-block', opacity: busy ? 0.6 : 1 }}
              onClick={busy || plan.sections.length === 0 ? undefined : handleBuild}
            >
              {busy ? 'Starting…' : 'Build the page'}
            </div>
            <div style={secondaryButtonSmall} onClick={() => setStage('brief')}>
              Back to the brief
            </div>
            <div style={hint}>
              About {plan.sections.length} GPU calls, one per section. Long lists are split so each part fits in one
              call.
            </div>
          </div>
          {error && <div style={errorText}>{error}</div>}
        </div>
      )}

      {stage === 'build' && plan && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ ...card, flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap' }}>
            <div style={{ flex: '1 1 320px', font: "700 13.5px 'Quicksand'", color: 'var(--ink)' }}>
              {progress
                ? building
                  ? `Writing ${progress.current} — section ${progress.done + 1} of ${progress.total}`
                  : `${progress.done} of ${progress.total} sections · ${progress.calls} GPU calls · ${Math.round(progress.seconds)}s of GPU`
                : 'Starting…'}
              {progress && progress.placeholders > 0 && !building && (
                <span style={{ color: '#a34a3a' }}>
                  {' '}
                  · {progress.placeholders} left as a placeholder — select it and rewrite
                </span>
              )}
            </div>
            {!busy && resumeAt < plan.sections.length && (
              <div style={secondaryButtonSmall} onClick={() => void build(resumeAt, plan)}>
                Resume from {sectionLabel(plan.sections[resumeAt])}
              </div>
            )}
            <div
              style={{ ...secondaryButtonSmall, opacity: busy ? 0.5 : 1 }}
              onClick={
                busy
                  ? undefined
                  : () => {
                      // The editor lives on this stage; leaving it drops the page.
                      if (saved || window.confirm('Go back to the outline? Unsaved edits to this page will be lost.')) {
                        setStage('plan')
                      }
                    }
              }
            >
              Back to the outline
            </div>
            <div
              style={{ ...primaryButton, padding: '9px 20px', opacity: busy ? 0.6 : 1 }}
              onClick={busy ? undefined : handleSave}
            >
              Save to Library
            </div>
            {saved && (
              <div style={secondaryButtonSmall} onClick={download}>
                Download index.html
              </div>
            )}
          </div>

          <div style={{ ...card, flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', padding: 14 }}>
            <div style={{ font: "700 13px 'Quicksand'", color: 'var(--ink)', minWidth: 180 }}>
              {selectedSection ? `Selected: ${sectionLabel(selectedSection)}` : 'Click a section on the page to rewrite it'}
            </div>
            <input
              type="text"
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void handleRevise()
              }}
              disabled={!selectedSection || revising || busy}
              placeholder="e.g. make it punchier and add a second button"
              style={{ ...textInput, flex: '1 1 300px' }}
            />
            <div
              style={{
                ...primaryButton,
                padding: '9px 20px',
                opacity: !selectedSection || revising || busy || !instruction.trim() ? 0.5 : 1
              }}
              onClick={!selectedSection || revising || busy ? undefined : handleRevise}
            >
              {revising ? 'Rewriting…' : 'Rewrite with AI'}
            </div>
          </div>

          {error && <div style={errorText}>{error}</div>}
          {saved && <div style={hint}>Saved to your Library and to {saved.path}</div>}

          <WebsiteEditor ref={editor} onSelectSection={setSelected} />
        </div>
      )}
    </div>
  )
}
