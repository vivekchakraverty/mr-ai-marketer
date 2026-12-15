import { useEffect, useRef, useState } from 'react'
import { deploySpace, getSpaceDeployStatus, type DeployableSpace, type SpaceDeployStatus } from '../api/client'
import { primaryButton, secondaryButtonSmall } from '../styles/styleKit'

/**
 * "Set it up for me": creates one of the app's own Spaces in the user's Hugging Face account
 * and follows it until it is running.
 *
 * The deploy itself runs in the backend, so leaving the screen doesn't stop it; coming back
 * picks the progress up again. As soon as the Space id is known it is handed to `onSpaceId`,
 * which saves it to Settings — the tool can be used the moment the Space reports running,
 * with no restart and nothing to paste.
 */
interface Props {
  spaceKey: DeployableSpace
  /** The id already in Settings, if any: the button then offers to update that Space. */
  currentSpaceId: string
  onSpaceId: (spaceId: string) => void
  /** Called once the Space reports running. */
  onReady?: () => void
  /** Every status update, for screens that hold their own controls back while it builds. */
  onStatus?: (status: SpaceDeployStatus['status']) => void
  compact?: boolean
}

const POLL_MS = 5000

function minutes(seconds: number): string {
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`
}

export default function DeploySpaceButton({ spaceKey, currentSpaceId, onSpaceId, onReady, onStatus, compact }: Props): React.JSX.Element {
  const [state, setState] = useState<SpaceDeployStatus | null>(null)
  const [error, setError] = useState('')
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const savedId = useRef(currentSpaceId)
  const callbacks = useRef({ onSpaceId, onReady, onStatus })
  callbacks.current = { onSpaceId, onReady, onStatus }

  function take(next: SpaceDeployStatus): void {
    setState(next)
    callbacks.current.onStatus?.(next.status)
    if (next.spaceId && next.spaceId !== savedId.current && next.status !== 'error') {
      savedId.current = next.spaceId
      callbacks.current.onSpaceId(next.spaceId)
    }
    if (next.status === 'ready') callbacks.current.onReady?.()
  }

  async function poll(): Promise<void> {
    try {
      const next = await getSpaceDeployStatus(spaceKey, savedId.current)
      take(next)
      if (next.status === 'running' || next.status === 'building') timer.current = setTimeout(() => void poll(), POLL_MS)
    } catch {
      timer.current = setTimeout(() => void poll(), POLL_MS * 2)
    }
  }

  useEffect(() => {
    // Pick up a deploy already in flight, or check on a Space set up before.
    void poll()
    return () => {
      if (timer.current) clearTimeout(timer.current)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [spaceKey])

  async function start(): Promise<void> {
    setError('')
    if (timer.current) clearTimeout(timer.current)
    try {
      take(await deploySpace(spaceKey))
      timer.current = setTimeout(() => void poll(), 1500)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }

  const working = state?.status === 'running' || state?.status === 'building'
  const exists = Boolean(currentSpaceId || state?.spaceId)
  const label = working ? 'Setting up…' : exists ? 'Re-deploy my Space' : 'Set it up for me'
  const tone =
    state?.status === 'error' ? '#a34a3a' : state?.status === 'ready' ? '#2f7a4f' : 'var(--ink-muted)'

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div
          style={{
            ...(compact || exists ? secondaryButtonSmall : { ...primaryButton, padding: '10px 22px' }),
            display: 'inline-block',
            opacity: working ? 0.6 : 1
          }}
          onClick={working ? undefined : () => void start()}
        >
          {label}
        </div>
        {state?.spaceUrl && (
          <div
            style={{ font: "700 12.5px 'Quicksand'", color: 'var(--accent)', cursor: 'pointer' }}
            onClick={() => void window.api.openExternal(state.spaceUrl)}
          >
            {state.spaceId} ↗
          </div>
        )}
      </div>
      {state && state.status !== 'idle' && state.message && (
        <div style={{ font: "600 12.5px 'Quicksand'", color: tone }}>
          {state.message}
          {working && state.elapsedSeconds > 0 ? ` (${minutes(state.elapsedSeconds)})` : ''}
        </div>
      )}
      {error && <div style={{ font: "700 12.5px 'Quicksand'", color: '#a34a3a' }}>{error}</div>}
    </div>
  )
}
