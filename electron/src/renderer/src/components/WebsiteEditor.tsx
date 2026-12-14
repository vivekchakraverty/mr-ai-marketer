import { forwardRef, useEffect, useImperativeHandle, useRef } from 'react'
import grapesjs, { type Component, type Editor } from 'grapesjs'
import 'grapesjs/dist/css/grapes.min.css'
// GrapesJS's panel icons are Font Awesome 4 classes, which it would otherwise fetch from a
// CDN at runtime — bundled instead, so the editor's toolbar works offline.
import 'font-awesome/css/font-awesome.min.css'
// Tailwind's in-browser build, bundled with the app so the canvas styles the page offline.
// The generated sections are written in Tailwind classes; this turns them into CSS inside
// the editor's iframe as they appear.
import tailwindBrowserUrl from '@tailwindcss/browser?url'

/**
 * The visual editor for Website Builder: GrapesJS, running inside this window.
 *
 * Every generated section carries `data-section-id`, which is how a click anywhere inside a
 * section is traced back to the plan entry it came from — that is what "Rewrite with AI"
 * acts on. The parent drives the editor through the handle below rather than through props,
 * because sections arrive one GPU call at a time and are appended as they come.
 */
export interface WebsiteEditorHandle {
  appendSection: (html: string) => void
  replaceSection: (sectionId: string, html: string) => boolean
  getSectionHtml: (sectionId: string) => string
  /** The page as it stands: body markup and whatever CSS the style manager added. */
  getPage: () => { html: string; css: string }
  clear: () => void
}

interface Props {
  onSelectSection: (sectionId: string | null) => void
}

const SECTION_ATTR = 'data-section-id'

function sectionOf(component: Component | null | undefined): Component | null {
  let c: Component | null | undefined = component
  while (c) {
    if (c.getAttributes()[SECTION_ATTR]) return c
    c = c.parent()
  }
  return null
}

const WebsiteEditor = forwardRef<WebsiteEditorHandle, Props>(function WebsiteEditor({ onSelectSection }, ref) {
  const container = useRef<HTMLDivElement>(null)
  const editor = useRef<Editor | null>(null)
  const onSelect = useRef(onSelectSection)
  onSelect.current = onSelectSection

  useEffect(() => {
    if (!container.current) return
    const ed = grapesjs.init({
      container: container.current,
      height: '100%',
      width: 'auto',
      fromElement: false,
      // The Library is where pages are kept; GrapesJS's own localStorage autosave would be a
      // second, invisible copy that outlives the screen.
      storageManager: false,
      // On by default in GrapesJS, and it reports to their server. This app sends no usage data.
      telemetry: false,
      cssIcons: '',
      components: '',
      canvas: { scripts: [tailwindBrowserUrl] },
      deviceManager: {
        devices: [
          { id: 'desktop', name: 'Desktop', width: '' },
          { id: 'tablet', name: 'Tablet', width: '768px', widthMedia: '992px' },
          { id: 'mobile', name: 'Mobile', width: '375px', widthMedia: '480px' }
        ]
      },
      blockManager: {
        blocks: [
          {
            id: 'wb-text',
            label: 'Text',
            content: '<p class="text-lg text-slate-700">Write something here.</p>'
          },
          {
            id: 'wb-heading',
            label: 'Heading',
            content: '<h2 class="text-3xl font-bold text-slate-900">A heading</h2>'
          },
          {
            id: 'wb-button',
            label: 'Button',
            content:
              '<a href="#" class="inline-block rounded-lg bg-slate-900 px-5 py-3 font-semibold text-white">Click me</a>'
          },
          {
            id: 'wb-image',
            label: 'Image',
            content: { type: 'image', attributes: { class: 'w-full rounded-xl' } },
            activate: true
          },
          {
            id: 'wb-section',
            label: 'Empty section',
            content: '<section class="px-6 py-16"><div class="mx-auto max-w-5xl"></div></section>'
          }
        ]
      }
    })
    ed.on('component:selected', (c: Component) => {
      const section = sectionOf(c)
      onSelect.current(section ? String(section.getAttributes()[SECTION_ATTR]) : null)
    })
    ed.on('component:deselected', () => {
      if (!ed.getSelected()) onSelect.current(null)
    })
    editor.current = ed
    return () => {
      ed.destroy()
      editor.current = null
    }
  }, [])

  useImperativeHandle(
    ref,
    () => {
      const find = (id: string): Component | undefined =>
        editor.current?.getWrapper()?.find(`[${SECTION_ATTR}="${CSS.escape(id)}"]`)[0]
      return {
        appendSection: (html) => {
          editor.current?.addComponents(html)
        },
        replaceSection: (id, html) => {
          const c = find(id)
          if (!c) return false
          const selected = editor.current?.getSelected()
          if (selected && sectionOf(selected) === c) editor.current?.select()
          c.replaceWith(html)
          return true
        },
        getSectionHtml: (id) => find(id)?.toHTML() ?? '',
        getPage: () => {
          const ed = editor.current
          if (!ed) return { html: '', css: '' }
          const html = ed
            .getHtml()
            .replace(/^\s*<body[^>]*>/i, '')
            .replace(/<\/body>\s*$/i, '')
          return { html, css: ed.getCss() ?? '' }
        },
        clear: () => {
          editor.current?.setComponents('')
          onSelect.current(null)
        }
      }
    },
    []
  )

  return (
    <div
      style={{
        height: 720,
        border: '2.5px solid var(--border)',
        borderRadius: 16,
        overflow: 'hidden',
        background: '#fff'
      }}
    >
      <div ref={container} style={{ height: '100%' }} />
    </div>
  )
})

export default WebsiteEditor
