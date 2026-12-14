import { useRef, useState } from 'react'

interface Props {
  children: React.ReactNode
  style: React.CSSProperties
  onPick: (file: File) => Promise<void>
}

/** A button that asks for one picture from this computer. */
export default function PictureButton({ children, style, onPick }: Props): React.JSX.Element {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  return (
    <>
      <button type="button" style={{ ...style, opacity: busy ? 0.6 : 1 }} disabled={busy} onClick={() => input.current?.click()}>
        {busy ? 'Adding…' : children}
      </button>
      <input
        ref={input}
        type="file"
        aria-label="Picture file"
        accept="image/png,image/jpeg,image/webp,image/gif"
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0]
          // Cleared so that picking the same file twice still counts as a change.
          e.target.value = ''
          if (!file) return
          setBusy(true)
          void onPick(file).finally(() => setBusy(false))
        }}
      />
    </>
  )
}
