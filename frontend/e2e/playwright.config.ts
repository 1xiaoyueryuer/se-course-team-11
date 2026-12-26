import fs from 'node:fs'

import { defineConfig } from '@playwright/test'

function browserChannel(): string | undefined {
  const configured = process.env.E2E_BROWSER_CHANNEL?.trim()
  if (configured) {
    return configured === 'chromium' ? undefined : configured
  }
  if (process.platform === 'win32') {
    if (fs.existsSync('C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe')) {
      return 'chrome'
    }
    if (fs.existsSync('C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe')) {
      return 'msedge'
    }
  }
  return undefined
}

type BrowserName = 'chromium' | 'firefox' | 'webkit'

function selectedBrowser(): { browserName?: BrowserName; channel?: string } {
  const configured = (
    process.env.E2E_BROWSER ??
    process.env.E2E_BROWSER_CHANNEL ??
    ''
  )
    .trim()
    .toLowerCase()
  if (configured === 'chromium' || configured === 'firefox' || configured === 'webkit') {
    return { browserName: configured }
  }
  if (configured === 'chrome' || configured === 'msedge') {
    return { channel: configured }
  }
  return { channel: browserChannel() }
}

const browser = selectedBrowser()
const usesChromium = browser.browserName !== 'firefox' && browser.browserName !== 'webkit'

export default defineConfig({
  testDir: './tests',
  timeout: 90_000,
  expect: { timeout: 12_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    headless: true,
    viewport: { width: 1440, height: 900 },
    ...(browser.browserName ? { browserName: browser.browserName } : {}),
    ...(browser.channel ? { channel: browser.channel } : {}),
    ...(browser.browserName === 'firefox'
      ? { firefoxUserPrefs: { 'network.proxy.type': 0 } }
      : {}),
    launchOptions: usesChromium ? { args: ['--no-proxy-server'] } : {},
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
})
