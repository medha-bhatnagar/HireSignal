import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

const root = import.meta.dirname
const LOCAL_SERVER = 'http://127.0.0.1:8000'

/** The live server's address, from live-server.json. */
function liveServer() {
  const { url } = JSON.parse(readFileSync(resolve(root, 'live-server.json'), 'utf8'))
  if (!/^https:\/\/[^/]+$/.test(url)) {
    throw new Error('Put your server address in live-server.json, like https://example.vercel.app with no / at the end.')
  }
  return url as string
}

/** Lets the extension reach its server, which depends on the kind of build. */
function manifest(server: string, outDir: string, forStore: boolean): Plugin {
  return {
    name: 'hiresignal-manifest',
    closeBundle() {
      const file = resolve(root, outDir, 'manifest.json')
      const json = JSON.parse(readFileSync(file, 'utf8'))
      json.host_permissions.push(`${server}/*`)
      // "key" gives copies installed by hand a permanent ID. The Chrome Web
      // Store assigns its own.
      if (forStore) delete json.key
      writeFileSync(file, JSON.stringify(json, null, 2))
    },
  }
}

// The PDF library can load a viewer script from the internet. HireSignal never
// uses that, and the Chrome Web Store rejects extensions that contain the address.
const PDF_VIEWER = 'https://cdnjs.cloudflare.com/ajax/libs/pdfobject/2.1.1/pdfobject.min.js'

function noRemoteCode(): Plugin {
  return {
    name: 'hiresignal-no-remote-code',
    renderChunk: (code) => ({ code: code.replaceAll(PDF_VIEWER, ''), map: null }),
    generateBundle(_, bundle) {
      for (const file of Object.values(bundle)) {
        if (file.type === 'chunk' && /https?:\/\/[^\s"'`]+\.js\b/.test(file.code)) {
          this.error(`${file.fileName} contains the address of a script on the internet.`)
        }
      }
    },
  }
}

// npm run build        your own computer's server, saved in dist
// npm run build:live   the live server, saved in dist-live, for sharing by hand
// npm run build:store  the live server, saved in dist-store, for the Chrome Web Store
export default defineConfig(({ command, mode }) => {
  const online = command === 'build' && (mode === 'live' || mode === 'store')
  const server = online ? liveServer() : LOCAL_SERVER
  const outDir = online ? `dist-${mode}` : 'dist'
  return {
    define: { __BACKEND_URL__: JSON.stringify(server) },
    plugins: [react(), noRemoteCode(), manifest(server, outDir, mode === 'store')],
    build: {
      outDir,
      rollupOptions: {
        // Extras for turning web pages into PDFs, which HireSignal doesn't do.
        external: ['html2canvas', 'dompurify', 'canvg'],
        input: {
          main: resolve(root, 'index.html'),
          // Chrome loads this one directly, by the name in manifest.json, so it
          // needs its own file with a name that never changes.
          background: resolve(root, 'src/background.ts'),
        },
        output: {
          entryFileNames: (chunk) =>
            chunk.name === 'background' ? 'background.js' : 'assets/[name]-[hash].js',
        },
      },
    },
  }
})
