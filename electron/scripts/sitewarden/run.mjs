// SiteWarden's own tests, ported with the module. Bundles each one with Electron stubbed out and ?raw imports
// inlined, then runs it. Needs Node 22.5+ (node:sqlite) and Python 3. Run from electron/: npm run test:sitewarden
// For the slow scan with real Nuclei and ZAP: npm run test:sitewarden -- deep-e2e
import { build } from 'esbuild'
import { mkdtempSync, readFileSync, rmSync } from 'fs'
import { tmpdir } from 'os'
import { dirname, join, resolve } from 'path'
import { execFileSync } from 'child_process'

const raw = {
  name: 'raw',
  setup(b) {
    b.onResolve({ filter: /\?raw$/ }, (a) => ({ path: resolve(dirname(a.importer), a.path.replace(/\?raw$/, '')), namespace: 'raw' }))
    b.onLoad({ filter: /.*/, namespace: 'raw' }, (a) => ({ contents: readFileSync(a.path, 'utf8'), loader: 'text' }))
  }
}
// Not under out/: everything there ships in the installer.
const outdir = mkdtempSync(join(tmpdir(), 'sitewarden-test-'))
const names = process.argv[2] ? [process.argv[2]] : ['phase2', 'phase3', 'phase4', 'backup', 'integration']
try {
  for (const name of names) {
    const outfile = join(outdir, `${name}.mjs`)
    await build({
      entryPoints: [`scripts/sitewarden/${name}${name.includes('e2e') ? '' : '.test'}.ts`],
      bundle: true,
      platform: 'node',
      format: 'esm',
      outfile,
      alias: { electron: './scripts/sitewarden/electron-stub.ts' },
      plugins: [raw],
      logLevel: 'warning',
      external: ['node:sqlite']
    })
    console.log(`\n# ${name}`)
    execFileSync(process.execPath, [outfile], { stdio: 'inherit' })
  }
} finally {
  rmSync(outdir, { recursive: true, force: true })
}
