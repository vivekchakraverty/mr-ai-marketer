import { useState } from 'react'
import SegmentedControl from '../components/SegmentedControl'
import WebsiteFromDesign from '../components/WebsiteFromDesign'
import WebsiteFromLayout from '../components/WebsiteFromLayout'
import { useAppStore } from '../state/store'

const FROM_DESIGN = 'From a design'
const FROM_LAYOUT = 'From a layout'

/**
 * Website Builder has two starting points: a finished design to turn into code, or one of the
 * research-based layouts to have written from a description.
 *
 * Once opened, a tab stays mounted and is only hidden, so switching tabs never loses a build.
 */
export default function WebsiteBuilder(): React.JSX.Element {
  const goCreate = useAppStore((s) => s.goCreate)
  const [mode, setMode] = useState(FROM_DESIGN)
  const [layoutOpened, setLayoutOpened] = useState(false)

  return (
    <div>
      <div style={{ maxWidth: 1320, margin: '0 auto', padding: '22px 34px 0' }}>
        <div
          style={{ font: "700 13px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer', marginBottom: 14, width: 'fit-content' }}
          onClick={goCreate}
        >
          ← Create
        </div>
        <div style={{ width: 'fit-content' }}>
          <SegmentedControl
            options={[FROM_DESIGN, FROM_LAYOUT]}
            value={mode}
            onChange={(v) => {
              setMode(v)
              if (v === FROM_LAYOUT) setLayoutOpened(true)
            }}
          />
        </div>
      </div>
      <div style={{ display: mode === FROM_DESIGN ? 'block' : 'none' }}>
        <WebsiteFromDesign />
      </div>
      {layoutOpened && (
        <div style={{ display: mode === FROM_LAYOUT ? 'block' : 'none' }}>
          <WebsiteFromLayout />
        </div>
      )}
    </div>
  )
}
