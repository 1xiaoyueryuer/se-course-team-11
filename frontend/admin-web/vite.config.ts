import { cpSync, existsSync, mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

const require = createRequire(import.meta.url)

// OCR 资源从 node_modules 复制到 public/tesseract（被 .gitignore 忽略），
// 使浏览器完全离线加载 worker、wasm 内核与英文模型，不访问外部 CDN。
function prepareOcrAssets(): void {
  const targetRoot = fileURLToPath(new URL('./public/tesseract', import.meta.url))
  const coreTarget = path.join(targetRoot, 'core')
  mkdirSync(coreTarget, { recursive: true })
  const tesseractPkg = require.resolve('tesseract.js/package.json')
  const tesseractRequire = createRequire(tesseractPkg)
  const corePkg = tesseractRequire.resolve('tesseract.js-core/package.json')
  const engPkg = require.resolve('@tesseract.js-data/eng/package.json')
  const files: Array<[string, string]> = [
    [
      path.join(path.dirname(tesseractPkg), 'dist', 'worker.min.js'),
      path.join(targetRoot, 'worker.min.js'),
    ],
    [
      path.join(path.dirname(corePkg), 'tesseract-core-relaxedsimd-lstm.wasm.js'),
      path.join(coreTarget, 'tesseract-core-relaxedsimd-lstm.wasm.js'),
    ],
    [
      path.join(path.dirname(corePkg), 'tesseract-core-simd-lstm.wasm.js'),
      path.join(coreTarget, 'tesseract-core-simd-lstm.wasm.js'),
    ],
    [
      path.join(path.dirname(corePkg), 'tesseract-core-lstm.wasm.js'),
      path.join(coreTarget, 'tesseract-core-lstm.wasm.js'),
    ],
    [
      path.join(path.dirname(engPkg), '4.0.0_best_int', 'eng.traineddata.gz'),
      path.join(targetRoot, 'eng.traineddata.gz'),
    ],
  ]
  for (const [source, target] of files) {
    if (existsSync(source)) {
      cpSync(source, target)
    }
  }
}

prepareOcrAssets()

// 开发端口固定 5175（与架构方案一致）；浏览器只访问网关，开发时用代理转发 /api。
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5175,
    strictPort: true,
    proxy: {
      '/api': {
        target: process.env.VITE_PROXY_TARGET ?? 'http://127.0.0.1:8080',
        changeOrigin: true,
      },
    },
  },
})
