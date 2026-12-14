// SiteWarden, the website security module (https://github.com/vivekchakraverty/sitewarden), running inside this
// app's main process. Everything in this folder is SiteWarden's engine, ported from the standalone app; this file
// is the only part that replaces its own index.ts. Data lives in <workspace>/sitewarden.
import { app, BrowserWindow, dialog, ipcMain, shell } from 'electron'
import { readFileSync, statSync, writeFileSync } from 'fs'
import type { DeepOptions, DeployOptions, KeyName, ScannerSettings, ToolProgress, VmSettings } from '../../shared/sitewarden'
import { agentAck, agentApprove, agentSummary, guardSnippet } from './cloudflare/agent'
import { connect as cfConnect, deploy as cfDeploy, disconnect as cfDisconnect, removeAgent, status as cfStatus } from './cloudflare/deploy'
import { applyCspFix, applyItems, cspCheck, hardening, revert } from './cloudflare/hardening'
import { applyBackup, buildBackup, parseBackup, preview as backupPreview, type BackupFile } from './backup'
import { addDomain, verifyDomain } from './domains'
import { getFix } from './fixes'
import { renderReport } from './report'
import { activeScan, cancelScan, runScan } from './scanners'
import * as tools from './tools/manager'
import { autoSetupState, runAutoSetup, stopAutoSetup } from './tools/autosetup'
import * as vm from './oracle/vm'
import { clearKey, encryptionAvailable, getKey, listKeys, setKey } from './secrets'
import { store } from './store'

/** The SiteWarden release this folder was ported from. */
const SITEWARDEN_VERSION = '0.4.0'

/** Stops anything still scanning or installing, so no scanner outlives the app. */
export function stopSiteWarden(): void {
  stopAutoSetup()
  tools.killChildren()
}

const KEY_NAMES: KeyName[] = ['safeBrowsing', 'virusTotal', 'urlhaus']
const asKeyName = (n: unknown): KeyName => {
  if (!KEY_NAMES.includes(n as KeyName)) throw new Error('Unknown key name')
  return n as KeyName
}
const asString = (v: unknown, max = 4096): string => {
  if (typeof v !== 'string' || v.length > max) throw new Error('Invalid input')
  return v
}

/** The window a dialog belongs to. Dialogs are modal to it, so they can't get lost behind the app. */
const owner = (e: Electron.IpcMainInvokeEvent): BrowserWindow | null => BrowserWindow.fromWebContents(e.sender)

/** Everything the Security screen can ask for. Channels are prefixed so they can't collide with the app's own. */
export function registerSiteWardenIpc(): void {
  ipcMain.handle('sitewarden:domains:list', () => store.domains())
  ipcMain.handle('sitewarden:domains:add', (_e, input: unknown) => addDomain(asString(input, 300)))
  ipcMain.handle('sitewarden:domains:remove', (_e, id: unknown) => store.removeDomain(asString(id, 64)))
  ipcMain.handle('sitewarden:domains:verify', async (_e, id: unknown) => {
    const domainId = asString(id, 64)
    const wasVerified = Boolean(store.domain(domainId)?.verified)
    const r = await verifyDomain(domainId)
    // First verification: cover the new site and scan every property from the Oracle VM.
    if (r.ok && !wasVerified) r.followUp = await vm.onFirstVerified()
    return r
  })

  ipcMain.handle('sitewarden:keys:list', () => listKeys())
  ipcMain.handle('sitewarden:keys:set', (_e, name: unknown, value: unknown) => setKey(asKeyName(name), asString(value)))
  ipcMain.handle('sitewarden:keys:clear', (_e, name: unknown) => clearKey(asKeyName(name)))
  ipcMain.handle('sitewarden:keys:encryptionAvailable', () => encryptionAvailable())

  ipcMain.handle('sitewarden:scan:run', (e, id: unknown, deep: unknown) => {
    const d = (deep ?? {}) as Partial<DeepOptions>
    return runScan(
      asString(id, 64),
      (p) => {
        if (!e.sender.isDestroyed()) e.sender.send('sitewarden:scan:progress', p)
      },
      { nuclei: d.nuclei === true, zap: d.zap === true }
    )
  })
  ipcMain.handle('sitewarden:scan:cancel', (_e, id: unknown) => cancelScan(asString(id, 64)))
  ipcMain.handle('sitewarden:scan:active', (_e, id: unknown) => activeScan(asString(id, 64)))

  // Tool installs are long; the lock is shared with first-launch setup.
  const install = async (e: Electron.IpcMainInvokeEvent, label: string, fn: (p: (x: ToolProgress) => void) => Promise<void>) => {
    await tools.withInstallLock(label, () =>
      fn((p) => {
        if (!e.sender.isDestroyed()) e.sender.send('sitewarden:tools:progress', p)
      })
    )
    return tools.status()
  }
  ipcMain.handle('sitewarden:tools:status', () => tools.status())
  ipcMain.handle('sitewarden:tools:installNuclei', (e) => install(e, 'Installing Nuclei', (p) => tools.installNuclei(p)))
  ipcMain.handle('sitewarden:tools:updateTemplates', (e) => install(e, 'Updating templates', (p) => tools.updateTemplates(p)))
  ipcMain.handle('sitewarden:tools:installJava', (e) => install(e, 'Installing Java', (p) => tools.installJava(p)))
  ipcMain.handle('sitewarden:tools:chooseZapDir', async (e) => {
    const win = owner(e)
    if (!win) return tools.status()
    const r = await dialog.showOpenDialog(win, { title: 'Choose the OWASP ZAP installation folder', properties: ['openDirectory'] })
    if (!r.canceled && r.filePaths[0]) tools.setZapDir(r.filePaths[0])
    return tools.status()
  })
  ipcMain.handle('sitewarden:tools:resetZapDir', () => {
    tools.setZapDir(undefined)
    return tools.status()
  })
  ipcMain.handle('sitewarden:tools:remove', (_e, t: unknown) => {
    if (t !== 'nuclei' && t !== 'java') throw new Error('Invalid input')
    if (tools.installBusy()) throw new Error('Wait for the current install to finish.')
    tools.removeTool(t)
    return tools.status()
  })
  // Asked once each time the Security screen opens, which is also when a weekly template refresh is due.
  ipcMain.handle('sitewarden:tools:autoState', (e) => {
    const send = (channel: string, payload: unknown): void => {
      if (!e.sender.isDestroyed()) e.sender.send(channel, payload)
    }
    void runAutoSetup({ progress: (p) => send('sitewarden:tools:progress', p), state: (st) => send('sitewarden:tools:auto', st) })
    return autoSetupState()
  })
  ipcMain.handle('sitewarden:tools:stopAuto', () => stopAutoSetup())
  ipcMain.handle('sitewarden:tools:saveSettings', (_e, s: unknown) => {
    tools.saveSettings((s ?? {}) as ScannerSettings)
    return tools.status()
  })
  ipcMain.handle('sitewarden:scans:list', (_e, id: unknown) => store.scans(asString(id, 64)))
  ipcMain.handle('sitewarden:report:export', async (e, scanId: unknown) => {
    const win = owner(e)
    const scan = store.scan(asString(scanId, 64))
    if (!scan || !win) return null
    const stamp = scan.startedAt.slice(0, 10)
    const { canceled, filePath } = await dialog.showSaveDialog(win, {
      title: 'Save security report',
      defaultPath: `sitewarden-${scan.host}-${stamp}.html`,
      filters: [{ name: 'HTML report', extensions: ['html'] }]
    })
    if (canceled || !filePath) return null
    writeFileSync(filePath, renderReport(scan), 'utf8')
    return filePath
  })

  ipcMain.handle('sitewarden:settings:export', async (e, opts: unknown) => {
    const win = owner(e)
    if (!win) return null
    const o = (opts ?? {}) as { passphrase?: unknown; includeScans?: unknown }
    const passphrase = o.passphrase === undefined || o.passphrase === '' ? undefined : asString(o.passphrase, 1024)
    const file = buildBackup({ passphrase, includeScans: o.includeScans === true, appVersion: `${SITEWARDEN_VERSION} in Mr. AI Marketer ${app.getVersion()}` })
    const { canceled, filePath } = await dialog.showSaveDialog(win, {
      title: 'Save SiteWarden settings',
      defaultPath: `sitewarden-settings-${new Date().toISOString().slice(0, 10)}.swsettings`,
      filters: [{ name: 'SiteWarden settings', extensions: ['swsettings'] }]
    })
    if (canceled || !filePath) return null
    writeFileSync(filePath, JSON.stringify(file, null, 2), { encoding: 'utf8', mode: 0o600 })
    return filePath
  })
  // The picked file stays in the main process; the renderer only sees a preview and then confirms.
  let pendingImport: BackupFile | null = null
  ipcMain.handle('sitewarden:settings:pickImport', async (e) => {
    const win = owner(e)
    if (!win) return null
    const r = await dialog.showOpenDialog(win, {
      title: 'Load SiteWarden settings',
      properties: ['openFile'],
      filters: [{ name: 'SiteWarden settings', extensions: ['swsettings', 'json'] }]
    })
    if (r.canceled || !r.filePaths[0]) return null
    if (statSync(r.filePaths[0]).size > 64 * 1024 * 1024) throw new Error('That file is too large to be a SiteWarden settings file.')
    pendingImport = parseBackup(readFileSync(r.filePaths[0], 'utf8'))
    return backupPreview(pendingImport)
  })
  ipcMain.handle('sitewarden:settings:applyImport', (_e, passphrase: unknown) => {
    if (!pendingImport) throw new Error('Choose a settings file first.')
    const result = applyBackup(pendingImport, passphrase ? asString(passphrase, 1024) : undefined)
    pendingImport = null
    return result
  })

  ipcMain.handle('sitewarden:cf:status', () => cfStatus())
  ipcMain.handle('sitewarden:cf:connect', (_e, t: unknown) => cfConnect(asString(t, 200)))
  ipcMain.handle('sitewarden:cf:disconnect', () => cfDisconnect())
  ipcMain.handle('sitewarden:cf:deploy', async (_e, o: unknown) => {
    const opts = (o ?? {}) as Partial<DeployOptions>
    const before = new Set(store.domains().filter((d) => d.verified).map((d) => d.host))
    const r = await cfDeploy({
      accountId: asString(opts.accountId, 64),
      alertWebhook: opts.alertWebhook === undefined ? undefined : asString(opts.alertWebhook, 1000),
      copyKeys: opts.copyKeys === true,
      allZones: typeof opts.allZones === 'boolean' ? opts.allZones : undefined,
      injectGuard: typeof opts.injectGuard === 'boolean' ? opts.injectGuard : undefined
    })
    // Zones imported by "every zone" count as first verifications: have the Oracle VM scan everything.
    const added = r.sites.filter((h) => !before.has(h))
    if (added.length && getKey('vmToken')) {
      try {
        const q = await vm.scanAll()
        r.steps.push(`Oracle VM scan queued for all ${q.queued.length + q.alreadyQueued.length} site(s)`)
      } catch (e) {
        r.steps.push(`Could not queue Oracle VM scans: ${(e as Error).message}`)
      }
    }
    return r
  })
  ipcMain.handle('sitewarden:cf:removeAgent', () => removeAgent())
  ipcMain.handle('sitewarden:cf:hardening', (_e, id: unknown) => hardening(asString(id, 64)))
  ipcMain.handle('sitewarden:cf:apply', (_e, id: unknown, items: unknown) => {
    if (!Array.isArray(items) || items.length > 20) throw new Error('Invalid input')
    return applyItems(asString(id, 64), items.map((i) => asString(i, 64)))
  })
  ipcMain.handle('sitewarden:cf:changes', (_e, id: unknown) => store.changes(asString(id, 64)))
  ipcMain.handle('sitewarden:cf:revert', (_e, changeId: unknown) => {
    if (typeof changeId !== 'number' || !Number.isInteger(changeId)) throw new Error('Invalid input')
    return revert(changeId)
  })
  ipcMain.handle('sitewarden:csp:check', (_e, id: unknown) => cspCheck(asString(id, 64)))
  ipcMain.handle('sitewarden:csp:fix', (_e, id: unknown) => applyCspFix(asString(id, 64)))
  ipcMain.handle('sitewarden:agent:summary', (_e, id: unknown) => agentSummary(asString(id, 64)))
  ipcMain.handle('sitewarden:agent:approve', (_e, id: unknown, origin: unknown, approved: unknown) =>
    agentApprove(asString(id, 64), asString(origin, 300), approved === true)
  )
  ipcMain.handle('sitewarden:agent:ack', (_e, id: unknown) => agentAck(asString(id, 64)))
  ipcMain.handle('sitewarden:agent:snippet', (_e, id: unknown) => guardSnippet(asString(id, 64)))

  ipcMain.handle('sitewarden:vm:status', () => vm.status())
  ipcMain.handle('sitewarden:vm:setup', () => vm.setup())
  ipcMain.handle('sitewarden:vm:cloudInit', () => vm.cloudInit())
  ipcMain.handle('sitewarden:vm:saveCloudInit', async (e) => {
    const win = owner(e)
    const text = vm.cloudInit()
    if (!win) return null
    const { canceled, filePath } = await dialog.showSaveDialog(win, {
      title: 'Save cloud-init for the Oracle VM (contains a secret token)',
      defaultPath: 'sitewarden-cloud-init.yaml',
      filters: [{ name: 'cloud-init YAML', extensions: ['yaml', 'yml'] }]
    })
    if (canceled || !filePath) return null
    writeFileSync(filePath, text, { encoding: 'utf8', mode: 0o600 })
    return filePath
  })
  ipcMain.handle('sitewarden:vm:rotateToken', () => vm.rotateToken())
  ipcMain.handle('sitewarden:vm:scanNow', (_e, id: unknown) => vm.scanNow(asString(id, 64)))
  ipcMain.handle('sitewarden:vm:scanAll', () => vm.scanAll())
  ipcMain.handle('sitewarden:vm:saveSettings', (_e, s: unknown) => vm.saveSettings((s ?? {}) as VmSettings))
  ipcMain.handle('sitewarden:vm:import', () => vm.importResults())

  ipcMain.handle('sitewarden:fix:get', (_e, id: unknown) => getFix(asString(id, 64)))
  ipcMain.handle('sitewarden:shell:openExternal', (_e, url: unknown) => {
    const u = asString(url, 2048)
    if (!/^https:\/\//.test(u)) throw new Error('Only https links can be opened')
    return shell.openExternal(u)
  })
}
