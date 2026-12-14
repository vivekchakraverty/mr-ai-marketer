/** Electron wraps IPC errors as "Error invoking remote method 'x': Error: message". Keep only the message. */
export function errMsg(e: unknown): string {
  const m = e instanceof Error ? e.message : String(e)
  return m.replace(/^Error invoking remote method '[^']+': (Error: )?/, '')
}

export async function copy(text: string): Promise<void> {
  await navigator.clipboard.writeText(text)
}

export interface Question {
  text: string
  answer: (yes: boolean) => void
}

let show: ((q: Question) => void) | null = null

/** The Security screen registers itself here to draw the question. Returns a function that lets go. */
export function onQuestion(cb: (q: Question) => void): () => void {
  show = cb
  return () => {
    if (show === cb) show = null
  }
}

/**
 * An in-page yes or no. Not window.confirm: in Electron that native dialog leaves the app's date
 * pickers unable to open afterwards (see the note in routes/Distribute.tsx).
 */
export function askConfirm(text: string): Promise<boolean> {
  return new Promise((resolve) => {
    if (show) show({ text, answer: resolve })
    else resolve(false)
  })
}
