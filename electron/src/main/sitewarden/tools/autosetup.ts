// Keeps the deep-scan tools current, with visible progress and a Stop button. It runs when the Security
// screen is opened and only ever refreshes Nuclei templates older than 7 days. The standalone SiteWarden
// app also installs Nuclei and Java by itself; this app never downloads a tool the user didn't ask for,
// so those stay behind the buttons on the Deep scanners page.
// A failure is shown and retried next launch. Turn it off with Settings > autoInstall.
import type { AutoSetupState, ToolProgress } from '../../../shared/sitewarden'
import { installBusy, nucleiPath, settings, templatesUpdatedAt, updateTemplates, withInstallLock } from './manager'

const TEMPLATE_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000

let state: AutoSetupState = { running: false }
let controller: AbortController | null = null
/** One try per launch, so a refresh the user stopped doesn't start again on the next click. */
let tried = false

export const autoSetupState = (): AutoSetupState => state

export function stopAutoSetup(): void {
  controller?.abort()
}

interface Hooks {
  progress(p: ToolProgress): void
  state(s: AutoSetupState): void
}

export function templatesDue(): boolean {
  if (!nucleiPath()) return false
  const at = templatesUpdatedAt()
  return !at || Date.now() - new Date(at).getTime() > TEMPLATE_MAX_AGE_MS
}

export async function runAutoSetup(hooks: Hooks): Promise<void> {
  if (tried || state.running || installBusy() || !settings().autoInstall || !templatesDue()) return
  tried = true
  controller = new AbortController()
  const set = (s: Partial<AutoSetupState>): void => {
    state = { ...state, ...s }
    hooks.state(state)
  }
  set({ running: true, error: undefined })
  const step = 'Refreshing Nuclei templates'
  set({ step })
  try {
    await withInstallLock(step, () => updateTemplates((p) => hooks.progress(p), controller!.signal))
    set({ running: false, step: undefined, doneAt: new Date().toISOString() })
  } catch (e) {
    const msg = controller.signal.aborted ? 'Stopped.' : (e as Error).message
    set({ running: false, step: undefined, error: `${msg} It will try again next time you start the app.` })
  } finally {
    controller = null
  }
}
