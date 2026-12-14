import { app, shell, BrowserWindow, dialog, ipcMain } from 'electron'
import { copyFile, mkdir, readFile, stat, writeFile } from 'fs/promises'
import { basename, join } from 'path'
import { randomUUID } from 'crypto'
import { electronApp, optimizer, is } from '@electron-toolkit/utils'
import { startBackend, stopBackend, stopBackendAndWait, waitForBackendHealth, API_TOKEN, BACKEND_URL } from './backend'
import { assertWorkspaceAvailable, createWorkspace, getWorkspaces, initializeWorkspaces, markWorkspaceStarted, previousWorkspaceNeedsCleanup, renameWorkspace, selectWorkspace } from './workspaces'
import {
  getHfToken,
  getSettings,
  mastodonTokenFor,
  normaliseInstance,
  setHfToken,
  setSettings,
  type SettingsPatch
} from './settingsStore'
import { bootstrap, detectStatus, RebootRequiredError } from './dockerRuntime'
import {
  isActivepiecesRunning,
  hasBeenSetUp as activepiecesHasBeenSetUp,
  startActivepieces,
  startActivepiecesIfConfigured,
  stopActivepieces,
  stopStaleActivepieces
} from './activepieces'
import { hasBeenSetUp as leadgenHasBeenSetUp, isLeadgenRunning, startLeadgen, stopLeadgen, stopStaleLeadgen } from './leadgen'
import { registerSiteWardenIpc, stopSiteWarden } from './sitewarden'
import { checkForUpdate, downloadUpdate, getUpdateState, installUpdate, startUpdateWatch } from './updater'

let mainWindow: BrowserWindow | null = null
let workspaceSwitching = false
let distributionStartup: Promise<unknown> = Promise.resolve()

// Keep the fixed backend and Docker ports owned by one workspace process at a time. Acquire
// the lock before changing userData, so it is installation-wide rather than profile-wide.
const singleInstance = app.requestSingleInstanceLock()
if (!singleInstance) app.quit()
else initializeWorkspaces()

app.on('second-instance', () => {
  if (mainWindow?.isMinimized()) mainWindow.restore()
  mainWindow?.focus()
})

/**
 * The host the Mastodon embed in Engage is allowed to be.
 *
 * Read from settings at call time rather than captured once: the user can change
 * instance from the Post Creator without restarting the app, and a stale
 * allow-host would either pin the embed to the old server or block the new one.
 */
function embeddedInstanceHost(): string {
  const raw = (getSettings().mastodonInstance ?? '').trim()
  if (!raw) return ''
  try {
    return new URL(raw.includes('//') ? raw : `https://${raw}`).hostname.toLowerCase()
  } catch {
    return ''
  }
}

/**
 * Hosts the Community section embeds. Telegram Web sends frame-ancestors 'none' like
 * Mastodon does, so it is a <webview> for the same reason — and allow-listed here by exact
 * hostname rather than a suffix match, so a lookalike domain cannot slip through.
 */
const TELEGRAM_WEB_HOSTS = new Set(['web.telegram.org'])

function isEmbeddableUrl(url: string): boolean {
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    return false
  }
  if (parsed.protocol !== 'https:') return false

  const hostname = parsed.hostname.toLowerCase()
  if (TELEGRAM_WEB_HOSTS.has(hostname)) return true

  const host = embeddedInstanceHost()
  return Boolean(host) && hostname === host
}

async function createWindow(): Promise<void> {
  mainWindow = new BrowserWindow({
    width: 1360,
    height: 860,
    minWidth: 1040,
    minHeight: 680,
    show: false,
    autoHideMenuBar: true,
    backgroundColor: '#F1EEE2',
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      sandbox: false,
      // Engage embeds the user's own Mastodon instance. A Mastodon server sends
      // frame-ancestors 'none', so an iframe cannot show it — a <webview> loads it
      // as its own top-level document, which is the only way to have the real
      // client in the app. Locked down in will-attach-webview just below.
      webviewTag: true,
      // The theme tune is meant to start with the app. Chromium otherwise refuses any audio
      // until the user has clicked something. Scoped to this window: an attached <webview>
      // gets its own webPreferences, so an embedded page still can't autoplay at you.
      autoplayPolicy: 'no-user-gesture-required',
      additionalArguments: [
        `--backend-url=${BACKEND_URL}`,
        // The renderer needs the token to call the backend at all. argv rather than an IPC
        // round trip because the API client is used during module init, before any handler
        // could answer — and argv is already how the backend URL gets there.
        `--api-token=${API_TOKEN}`,
        ...(process.env.DEBUG_ROUTE ? [`--debug-route=${process.env.DEBUG_ROUTE}`] : [])
      ]
    }
  })

  // Whatever the renderer asks for, an attached webview gets no preload, no node,
  // and no src other than the instance the user configured. The renderer is ours,
  // but a webview renders someone else's HTML and this is the seam where that
  // stops being able to matter.
  mainWindow.webContents.on('will-attach-webview', (_event, webPreferences, params) => {
    delete webPreferences.preload
    webPreferences.nodeIntegration = false
    webPreferences.contextIsolation = true
    webPreferences.webSecurity = true
    if (!isEmbeddableUrl(String(params.src ?? ''))) params.src = 'about:blank'
  })

  mainWindow.on('ready-to-show', () => {
    mainWindow?.show()
    if (process.env.SCREENSHOT_PATH) {
      setTimeout(
        async () => {
          // capturePage only sees the viewport, so a long screen needs scrolling to before
          // the shot to check anything below the fold.
          const scroll = Number(process.env.SCREENSHOT_SCROLL)
          if (scroll) {
            // The page itself doesn't scroll — the header is fixed and the routes live in an
            // overflowing panel — so find whatever element is actually scrollable.
            await mainWindow!.webContents.executeJavaScript(`
              (() => {
                window.scrollTo(0, ${scroll})
                const el = Array.from(document.querySelectorAll('*')).find(
                  (e) => e.scrollHeight > e.clientHeight + 40 && /auto|scroll/.test(getComputedStyle(e).overflowY)
                )
                if (el) el.scrollTop = ${scroll}
              })()
            `)
            await new Promise((resolve) => setTimeout(resolve, 400))
          }
          const image = await mainWindow!.webContents.capturePage()
          const fs = await import('fs')
          fs.writeFileSync(process.env.SCREENSHOT_PATH!, image.toPNG())
          console.log(`[screenshot] saved to ${process.env.SCREENSHOT_PATH}`)
          app.quit()
        },
        Number(process.env.SCREENSHOT_DELAY_MS) || 2500
      )
    }
  })

  mainWindow.webContents.setWindowOpenHandler((details) => {
    shell.openExternal(details.url)
    return { action: 'deny' }
  })

  if (is.dev && process.env['ELECTRON_RENDERER_URL']) {
    await mainWindow.loadURL(process.env['ELECTRON_RENDERER_URL'])
  } else {
    await mainWindow.loadFile(join(__dirname, '../renderer/index.html'))
  }
}

/** Give the Tumblr timing watcher the credentials it cannot store for itself.
 *
 * Best effort: without them the watcher is simply inert, which is the correct state for an
 * install that has never connected Tumblr. Nothing else in the app changes.
 */
async function handOverTumblrKeys(): Promise<void> {
  try {
    const { tumblr } = getSettings()
    if (!tumblr?.consumerKey?.trim()) return
    await fetch(`${BACKEND_URL}/tumblr-timing/credentials`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-mraim-token': API_TOKEN },
      body: JSON.stringify({
        consumerKey: tumblr.consumerKey,
        consumerSecret: tumblr.consumerSecret,
        oauthToken: tumblr.oauthToken,
        oauthTokenSecret: tumblr.oauthTokenSecret
      })
    })
  } catch {
    // Backend not up, or Tumblr not set up. The watcher stays inert.
  }
}

/** Give Distribution's native media path the active Mastodon account for this launch.
 *
 * The token remains encrypted at rest by Electron safeStorage.  The Python scheduler keeps
 * this copy in memory only, which lets a post scheduled for later upload its attachment
 * without teaching Activepieces or the backend database how to persist the credential.
 */
/** Give the backend the poster Space this install owns, without waiting for a restart.
 *
 * backend.ts already puts these in the spawn environment, which covers every launch after
 * setup. It cannot cover the launch where setup HAPPENS — the Space is created minutes after
 * the backend started — so without this the walkthrough would finish, report success, and
 * leave scheduled posts going to the local scheduler until the app was restarted.
 */
/**
 * Tell the tray watcher which Space is the poster.
 *
 * healthmon reads its own configuration and cannot read ours — config.enc is encrypted with
 * safeStorage and nothing outside Electron can decrypt it. Its poster check therefore keyed
 * on an environment variable it never had, and reported "no poster Space configured" on every
 * run for months while the Space it was meant to be watching sat PAUSED and scheduled posts
 * silently stopped (2026-10-28).
 *
 * Only the id and the URL are written, and neither is a secret — the Space is public. The
 * token stays where it is; healthmon finds its own. Written on every handover rather than
 * once at provision time, so a Space that is re-created or renamed cannot leave a stale id
 * behind, and so installs that already have a Space pick it up on their next launch without
 * anyone re-running setup.
 */
async function publishPosterSpaceToHealthmon(): Promise<void> {
  try {
    const c = getSettings().cloudPosting
    if (!c.spaceId.trim()) return
    const path = join(app.getPath('userData'), 'healthmon.json')
    let current: Record<string, unknown> = {}
    try {
      current = JSON.parse(await readFile(path, 'utf-8')) as Record<string, unknown>
    } catch {
      // No config yet, or an unreadable one. The tray writes its own template on first run,
      // so the worst case is that it does that and this lands on the next handover.
      return
    }
    if (current.posterSpace === c.spaceId && current.posterSpaceUrl === c.spaceUrl) return
    await writeFile(
      path,
      JSON.stringify({ ...current, posterSpace: c.spaceId, posterSpaceUrl: c.spaceUrl }, null, 2),
      'utf-8'
    )
  } catch {
    // A watcher that is not configured is not a reason to fail a launch.
  }
}

async function handOverCloudPosting(): Promise<void> {
  void publishPosterSpaceToHealthmon()
  try {
    const c = getSettings().cloudPosting
    await fetch(`${BACKEND_URL}/cloud-posting/credentials`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-mraim-token': API_TOKEN },
      body: JSON.stringify({
        spaceId: c.spaceId,
        spaceUrl: c.spaceUrl,
        posterKey: c.posterKey,
        outboxRepo: c.outboxRepo,
        spaceToken: c.spaceToken
      })
    })
  } catch {
    // Not set up, or the backend is not answering yet. Cloud posting stays inert and
    // scheduled posts keep going out from this app, which is the previous behaviour.
  }
}

/** Give the blog scheduler the password or key for each connected website. Memory only on the
 * other side, so a post due later can go out without any of them being written to disk. */
async function handOverBlogSiteSecrets(): Promise<void> {
  try {
    await fetch(`${BACKEND_URL}/blog-publisher/credentials`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-mraim-token': API_TOKEN },
      body: JSON.stringify({ secrets: getSettings().blogSiteSecrets })
    })
  } catch {
    // Backend not up. Scheduled posts wait rather than fail until it has them.
  }
}

async function handOverMastodonKeys(): Promise<void> {
  try {
    const settings = getSettings()
    const instance = normaliseInstance(settings.mastodonInstance)
    const accessToken = mastodonTokenFor(instance)
    await fetch(`${BACKEND_URL}/distribution/mastodon-credentials`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-mraim-token': API_TOKEN },
      body: JSON.stringify({ instance, accessToken })
    })
  } catch {
    // No configured account (or backend unavailable) leaves native media delivery inert.
  }
}

if (singleInstance) app.whenReady().then(async () => {
  electronApp.setAppUserModelId('com.vivekchakraverty.mraimarketer')

  if (previousWorkspaceNeedsCleanup()) {
    try {
      await stopStaleActivepieces()
      await stopStaleLeadgen()
    } catch (err) {
      dialog.showErrorBox('Could not switch workspace safely', err instanceof Error ? err.message : String(err))
      app.quit()
      return
    }
  }
  markWorkspaceStarted()

  app.on('browser-window-created', (_, window) => {
    optimizer.watchWindowShortcuts(window)
  })

  // Keep the Mastodon embed pinned to the instance it belongs to. A link to
  // someone's blog, or to a profile on another server, opens in the real browser
  // instead of quietly turning the embed into a general-purpose browser inside the
  // app. will-redirect is deliberately left alone so a server-side login redirect
  // still works; a login flow that hands off to a different host mid-click will
  // land in the system browser, which is the safe direction to fail in.
  app.on('web-contents-created', (_event, contents) => {
    if (contents.getType() !== 'webview') return
    contents.setWindowOpenHandler(({ url }) => {
      void shell.openExternal(url)
      return { action: 'deny' }
    })
    contents.on('will-navigate', (event, url) => {
      if (isEmbeddableUrl(url)) return
      event.preventDefault()
      void shell.openExternal(url)
    })
  })

  ipcMain.handle('settings:get-hf-token', () => getHfToken())
  ipcMain.handle('settings:set-hf-token', (_event, token: string | null) => {
    setHfToken(token)
  })
  ipcMain.handle('settings:get-all', () => getSettings())
  ipcMain.handle('settings:set-all', (_event, partial: SettingsPatch) => {
    const updated = setSettings(partial)
    if (
      'mastodonInstance' in partial ||
      'mastodonAccessToken' in partial ||
      'mastodonAccounts' in partial
    ) {
      void handOverMastodonKeys()
    }
    if ('cloudPosting' in partial) {
      void handOverCloudPosting()
    }
    return updated
  })
  ipcMain.handle('workspaces:list', () => getWorkspaces())
  ipcMain.handle('workspaces:create', (_event, name: string) => createWorkspace(name))
  ipcMain.handle('workspaces:rename', (_event, id: string, name: string) => renameWorkspace(id, name))
  ipcMain.handle('workspaces:switch', async (_event, id: string) => {
    if (workspaceSwitching) throw new Error('A workspace switch is already in progress.')
    if (getWorkspaces().activeId === id) return
    // Validate before stopping anything. Keep the old registry active until every process
    // using its files and fixed ports has finished closing.
    assertWorkspaceAvailable(id)
    workspaceSwitching = true
    try {
      stopSiteWarden()
      await distributionStartup
      if (activepiecesHasBeenSetUp()) await stopActivepieces()
      await stopStaleActivepieces()
      if (leadgenHasBeenSetUp()) await stopLeadgen()
      await stopStaleLeadgen()
      await stopBackendAndWait()
      selectWorkspace(id)
      app.relaunch()
      app.quit()
    } catch (err) {
      workspaceSwitching = false
      throw err
    }
  })
  registerSiteWardenIpc()
  ipcMain.handle('shell:open-file', (_event, path: string) => shell.openPath(path))

  /**
   * Save bytes the renderer already holds to a location the user picks.
   *
   * The renderer sends the bytes rather than a path, and that is the point: it has them
   * anyway (it fetched the image to display it), and a handler that took a path would be
   * a "read any file on this machine and hand it back" primitive reachable from renderer
   * code. Nothing here touches the filesystem except the file the user just named in a
   * dialog they saw.
   */
  ipcMain.handle(
    'dialog:save-bytes',
    async (event, suggestedName: string, data: Uint8Array): Promise<boolean> => {
      const owner = BrowserWindow.fromWebContents(event.sender)
      const { canceled, filePath } = await (owner
        ? dialog.showSaveDialog(owner, { defaultPath: suggestedName })
        : dialog.showSaveDialog({ defaultPath: suggestedName }))
      if (canceled || !filePath) return false
      await writeFile(filePath, data)
      return true
    }
  )
  // Pick a video or audio file and put it somewhere the backend is already allowed to read.
  //
  // The copy is the point. The backend reads attachments only from its own outputs tree —
  // that containment check is what stops a compose request naming any file on the machine —
  // so handing it a raw path from a dialog would mean widening that rule for every caller.
  // Copying the chosen file in keeps one rule and one code path, at the cost of some disk.
  //
  // `allowAudio` follows the network being composed for, because the two are not
  // interchangeable downstream: Mastodon plays a sound file, Bluesky has no audio embed and
  // is given a rendered waveform video instead, and Tumblr's NPF video block takes neither.
  // Offering an mp3 on a screen that cannot post one would be a dialog that ends in a refusal.
  ipcMain.handle('video:choose', async (_event, allowAudio = false) => {
    const owner = BrowserWindow.getFocusedWindow()
    const video = ['mp4', 'mov', 'm4v', 'webm']
    const audio = ['mp3', 'm4a', 'aac', 'wav', 'flac', 'ogg', 'oga', 'opus']
    const options: Electron.OpenDialogOptions = {
      title: allowAudio ? 'Choose a video or audio file to post' : 'Choose a video to post',
      properties: ['openFile'],
      filters: allowAudio
        ? [
            { name: 'Video or audio', extensions: [...video, ...audio] },
            { name: 'Video', extensions: video },
            { name: 'Audio', extensions: audio }
          ]
        : [{ name: 'Video', extensions: video }]
    }
    const picked = await (owner ? dialog.showOpenDialog(owner, options) : dialog.showOpenDialog(options))
    if (picked.canceled || picked.filePaths.length === 0) return null

    const source = picked.filePaths[0]
    const stats = await stat(source)
    const name = basename(source)
    // A folder per pick, so two videos with the same name cannot overwrite each other.
    const folder = join(app.getPath('userData'), 'outputs', 'uploads', randomUUID())
    await mkdir(folder, { recursive: true })
    const destination = join(folder, name)
    await copyFile(source, destination)

    return {
      url: `/outputs/uploads/${basename(folder)}/${encodeURIComponent(name)}`,
      name,
      bytes: stats.size
    }
  })

  ipcMain.handle('shell:open-external', (_event, url: string) => shell.openExternal(url))
  ipcMain.handle('update:check', () => checkForUpdate())
  ipcMain.handle('update:download', () => downloadUpdate())
  ipcMain.handle('update:get-state', () => getUpdateState())
  // Returns nothing on purpose: the app is quitting, so there is no renderer left to
  // receive a result.
  ipcMain.handle('update:install', () => installUpdate())

  ipcMain.handle('distribution:detect-status', async () => {
    const dockerStatus = await detectStatus()
    const activepiecesRunning = dockerStatus.dockerRunning ? await isActivepiecesRunning() : false
    return { ...dockerStatus, activepiecesRunning }
  })
  ipcMain.handle('distribution:bootstrap', async (event) => {
    const sendProgress = (step: string): void => event.sender.send('distribution:bootstrap-progress', step)
    try {
      await bootstrap(sendProgress)
      sendProgress('Starting the distribution engine…')
      await startActivepieces()
      return { ok: true as const }
    } catch (err) {
      if (err instanceof RebootRequiredError) {
        return { ok: false as const, rebootRequired: true, message: err.message }
      }
      return { ok: false as const, rebootRequired: false, message: err instanceof Error ? err.message : String(err) }
    }
  })

  ipcMain.handle('leadgen:detect-status', async () => {
    const dockerStatus = await detectStatus()
    const leadgenRunning = dockerStatus.dockerRunning ? await isLeadgenRunning() : false
    return { ...dockerStatus, leadgenRunning }
  })
  ipcMain.handle('leadgen:bootstrap', async (event) => {
    const sendProgress = (step: string): void => event.sender.send('leadgen:bootstrap-progress', step)
    try {
      await bootstrap(sendProgress)
      sendProgress('Starting the lead generation engine…')
      await startLeadgen()
      return { ok: true as const }
    } catch (err) {
      if (err instanceof RebootRequiredError) {
        return { ok: false as const, rebootRequired: true, message: err.message }
      }
      return { ok: false as const, rebootRequired: false, message: err instanceof Error ? err.message : String(err) }
    }
  })

  startBackend()
  try {
    await waitForBackendHealth()
  } catch (err) {
    console.error('Backend failed to become healthy:', err)
  }

  // Hand the Tumblr timing watcher its keys, if Tumblr is connected. Per launch, and only
  // into memory — the backend never writes credentials down, so this is how a background
  // collection that must survive weeks gets what it needs without anything landing on disk.
  void handOverTumblrKeys()
  void handOverMastodonKeys()
  void handOverCloudPosting()
  void handOverBlogSiteSecrets()

  await createWindow()

  // After the window exists, so the first check has somewhere to push its result to.
  startUpdateWatch()

  // Bring the distribution engine up in the background.
  //
  // Deliberately not awaited: starting the WSL2 VM and the container can take the better
  // part of a minute, and none of the app's other screens need it. Blocking here would
  // trade a working Distribute tab for a minute of empty window on every launch.
  //
  // It only starts what is already installed and configured — see
  // startActivepiecesIfConfigured. A machine that has never set it up, or has no Docker,
  // is left alone rather than prompted, because installing that is a decision the user
  // makes on the Distribute screen and it can require a reboot.
  distributionStartup = startActivepiecesIfConfigured()
    .then((outcome) => {
      if (outcome === 'started') console.log('[distribution] engine started')
      else if (outcome !== 'already-running') console.log(`[distribution] engine not started: ${outcome}`)
    })
    .catch((err) => {
      // Never fatal. The Distribute screen already explains an engine that is down, and
      // the app has to open whether or not Docker cooperates.
      console.error('[distribution] could not start the engine automatically:', err)
    })

  app.on('activate', function () {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

app.on('window-all-closed', () => {
  if (!singleInstance || workspaceSwitching) return
  stopBackend()
  void stopActivepieces()
  void stopLeadgen()
  if (process.platform !== 'darwin') {
    app.quit()
  }
})

app.on('before-quit', () => {
  stopSiteWarden()
  if (!singleInstance || workspaceSwitching) return
  stopBackend()
  void stopActivepieces()
  void stopLeadgen()
})
