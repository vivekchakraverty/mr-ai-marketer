import { ipcRenderer } from 'electron'
import type { AutoSetupState, ScanProgress, SiteWardenApi, ToolProgress } from '../shared/sitewarden'

/** SiteWarden's API for the Security screen, exposed as window.sitewarden. */
export const sitewardenApi: SiteWardenApi = {
  listDomains: () => ipcRenderer.invoke('sitewarden:domains:list'),
  addDomain: (input) => ipcRenderer.invoke('sitewarden:domains:add', input),
  removeDomain: (id) => ipcRenderer.invoke('sitewarden:domains:remove', id),
  verifyDomain: (id) => ipcRenderer.invoke('sitewarden:domains:verify', id),

  listKeys: () => ipcRenderer.invoke('sitewarden:keys:list'),
  setKey: (name, value) => ipcRenderer.invoke('sitewarden:keys:set', name, value),
  clearKey: (name) => ipcRenderer.invoke('sitewarden:keys:clear', name),
  encryptionAvailable: () => ipcRenderer.invoke('sitewarden:keys:encryptionAvailable'),

  runScan: (id, deep) => ipcRenderer.invoke('sitewarden:scan:run', id, deep),
  cancelScan: (id) => ipcRenderer.invoke('sitewarden:scan:cancel', id),
  activeScan: (id) => ipcRenderer.invoke('sitewarden:scan:active', id),
  listScans: (id) => ipcRenderer.invoke('sitewarden:scans:list', id),
  exportReport: (scanId) => ipcRenderer.invoke('sitewarden:report:export', scanId),
  onScanProgress: (cb) => {
    const listener = (_e: unknown, p: ScanProgress): void => cb(p)
    ipcRenderer.on('sitewarden:scan:progress', listener)
    return () => ipcRenderer.removeListener('sitewarden:scan:progress', listener)
  },

  getFix: (id) => ipcRenderer.invoke('sitewarden:fix:get', id),
  openExternal: (url) => ipcRenderer.invoke('sitewarden:shell:openExternal', url),

  cfStatus: () => ipcRenderer.invoke('sitewarden:cf:status'),
  cfConnect: (token) => ipcRenderer.invoke('sitewarden:cf:connect', token),
  cfDisconnect: () => ipcRenderer.invoke('sitewarden:cf:disconnect'),
  cfDeploy: (opts) => ipcRenderer.invoke('sitewarden:cf:deploy', opts),
  cfRemoveAgent: () => ipcRenderer.invoke('sitewarden:cf:removeAgent'),
  cfHardening: (id) => ipcRenderer.invoke('sitewarden:cf:hardening', id),
  cfApply: (id, items) => ipcRenderer.invoke('sitewarden:cf:apply', id, items),
  cfChanges: (id) => ipcRenderer.invoke('sitewarden:cf:changes', id),
  cfRevert: (changeId) => ipcRenderer.invoke('sitewarden:cf:revert', changeId),

  cspCheck: (id) => ipcRenderer.invoke('sitewarden:csp:check', id),
  cspFix: (id) => ipcRenderer.invoke('sitewarden:csp:fix', id),
  agentSummary: (id) => ipcRenderer.invoke('sitewarden:agent:summary', id),
  agentApprove: (id, origin, approved) => ipcRenderer.invoke('sitewarden:agent:approve', id, origin, approved),
  agentAckAlerts: (id) => ipcRenderer.invoke('sitewarden:agent:ack', id),
  guardSnippet: (id) => ipcRenderer.invoke('sitewarden:agent:snippet', id),

  toolsStatus: () => ipcRenderer.invoke('sitewarden:tools:status'),
  installNuclei: () => ipcRenderer.invoke('sitewarden:tools:installNuclei'),
  updateTemplates: () => ipcRenderer.invoke('sitewarden:tools:updateTemplates'),
  installJava: () => ipcRenderer.invoke('sitewarden:tools:installJava'),
  chooseZapDir: () => ipcRenderer.invoke('sitewarden:tools:chooseZapDir'),
  resetZapDir: () => ipcRenderer.invoke('sitewarden:tools:resetZapDir'),
  removeTool: (t) => ipcRenderer.invoke('sitewarden:tools:remove', t),
  saveScannerSettings: (s) => ipcRenderer.invoke('sitewarden:tools:saveSettings', s),
  onToolProgress: (cb) => {
    const listener = (_e: unknown, p: ToolProgress): void => cb(p)
    ipcRenderer.on('sitewarden:tools:progress', listener)
    return () => ipcRenderer.removeListener('sitewarden:tools:progress', listener)
  },
  vmStatus: () => ipcRenderer.invoke('sitewarden:vm:status'),
  vmSetup: () => ipcRenderer.invoke('sitewarden:vm:setup'),
  vmCloudInit: () => ipcRenderer.invoke('sitewarden:vm:cloudInit'),
  vmSaveCloudInit: () => ipcRenderer.invoke('sitewarden:vm:saveCloudInit'),
  vmRotateToken: () => ipcRenderer.invoke('sitewarden:vm:rotateToken'),
  vmScanNow: (id) => ipcRenderer.invoke('sitewarden:vm:scanNow', id),
  vmScanAll: () => ipcRenderer.invoke('sitewarden:vm:scanAll'),
  vmSaveSettings: (s) => ipcRenderer.invoke('sitewarden:vm:saveSettings', s),
  vmImport: () => ipcRenderer.invoke('sitewarden:vm:import'),
  settingsExport: (opts) => ipcRenderer.invoke('sitewarden:settings:export', opts),
  settingsPickImport: () => ipcRenderer.invoke('sitewarden:settings:pickImport'),
  settingsApplyImport: (passphrase) => ipcRenderer.invoke('sitewarden:settings:applyImport', passphrase),
  autoSetupState: () => ipcRenderer.invoke('sitewarden:tools:autoState'),
  stopAutoSetup: () => ipcRenderer.invoke('sitewarden:tools:stopAuto'),
  onAutoSetup: (cb) => {
    const listener = (_e: unknown, s: AutoSetupState): void => cb(s)
    ipcRenderer.on('sitewarden:tools:auto', listener)
    return () => ipcRenderer.removeListener('sitewarden:tools:auto', listener)
  }
}
