import http from 'node:http'

import { expect, test, type Page } from '@playwright/test'

import { DEMO_PASSWORD, STUDENT_URL, loginViaUnified } from './helpers'

const CUTOFF_NOTICE =
  '公开答复语料截至 2026-10-29，无后续更新；请以最新正式答复或相关部门确认为准。'

function sseBody(events: Array<{ event: string; data: Record<string, unknown> }>): string {
  return events
    .map(({ event, data }) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
    .join('')
}

const CITATIONS = [
  {
    rank: 1,
    consultation_id: '20261029-001',
    unit_name: '后勤服务中心',
    published_at: '2026-10-29T00:00:00',
    source_url: 'https://example.invalid/public/1',
    snippet: '宿舍报修可在意见通提交报修建议。',
    referenced: true,
  },
]

const ANSWER = '宿舍报修可在意见通提交报修建议。[来源 1]'

async function gotoAiChat(page: Page): Promise<void> {
  await loginViaUnified(page, 'student01', DEMO_PASSWORD, 'student')
  await page.getByRole('menuitem', { name: '智能问答' }).click()
  await expect(page).toHaveURL(`${STUDENT_URL}/ai`)
}

async function stubConversations(page: Page): Promise<void> {
  await page.route('**/api/v1/ai/conversations*', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], page: 1, page_size: 50, total: 0 }),
    })
  })
}

test('转人工关键词预填上一条真实问题且不自动提交，AI 标识与语料时效、复制与停止按钮可见', async ({
  page,
}) => {
  let chatCalls = 0
  await gotoAiChat(page)
  await stubConversations(page)

  await page.route('**/api/v1/ai/chat*', async (route) => {
    chatCalls += 1
    await route.fulfill({
      status: 200,
      contentType: 'text/event-stream; charset=utf-8',
      body: sseBody([
        { event: 'meta', data: { conversation_id: 101 } },
        { event: 'delta', data: { content: ANSWER } },
        { event: 'citations', data: { items: CITATIONS } },
        { event: 'done', data: { has_basis: true, transfer_hint: false } },
      ]),
    })
  })

  // 语料时效边界与停止生成按钮始终可见；未发送时停止按钮禁用
  await expect(page.getByText(CUTOFF_NOTICE)).toBeVisible()
  await expect(page.getByRole('button', { name: '停止生成' })).toBeVisible()
  await expect(page.getByRole('button', { name: '停止生成' })).toBeDisabled()

  const questionInput = page.getByPlaceholder('输入你想了解的校园事务问题…')
  await questionInput.fill('宿舍怎么报修')
  await page.getByRole('button', { name: '发送', exact: true }).click()

  await expect(page.getByText('AI 生成').first()).toBeVisible()
  await expect(page.locator('.answer-text').first()).toContainText('宿舍报修可在意见通提交报修建议。')
  await expect(page.getByRole('button', { name: '📋 复制' })).toBeVisible()
  await expect(page.getByText('后勤服务中心')).toBeVisible()
  await expect(page.getByText('2026-10-29').first()).toBeVisible()
  await expect(page.getByRole('link', { name: '查看原文 ↗' })).toBeVisible()

  // 复制按钮调用 navigator.clipboard.writeText
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  await page.getByRole('button', { name: '📋 复制' }).click()
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(ANSWER)

  // 输入「转人工」不调用 AI 聊天，预填上一句真实问题，且不自动提交
  await questionInput.fill('转人工')
  await questionInput.press('Enter')
  await expect(page).toHaveURL(`${STUDENT_URL}/submit?content=${encodeURIComponent('宿舍怎么报修')}`)
  await expect(page.locator('textarea')).toHaveValue('宿舍怎么报修')
  await expect(page.getByRole('button', { name: '提交', exact: true })).toBeVisible()
  expect(chatCalls).toBe(1)
})

test('停止生成中止 SSE 请求并保留已输出文本，标记为已停止', async ({ page }) => {
  await gotoAiChat(page)
  await stubConversations(page)

  // 本地流式服务只推送 meta 与首段 delta，不推送 done，直到浏览器主动断开
  let disconnected = false
  const server = http.createServer((req, res) => {
    const cors = {
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Headers': '*',
    }
    if (req.method === 'OPTIONS') {
      res.writeHead(204, cors)
      res.end()
      return
    }
    res.writeHead(200, {
      ...cors,
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-cache',
    })
    res.write(sseBody([
      { event: 'meta', data: { conversation_id: 102 } },
      { event: 'delta', data: { content: '已收到的部分答复' } },
    ]))
    res.on('close', () => { disconnected = true })
  })
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
  const address = server.address()
  if (!address || typeof address === 'string') throw new Error('无法获取本地流式服务端口')

  try {
    await page.route('**/api/v1/ai/chat*', (route) =>
      route.continue({ url: `http://127.0.0.1:${address.port}/chat` }),
    )
    await page.getByPlaceholder('输入你想了解的校园事务问题…').fill('宿舍怎么报修')
    await page.getByRole('button', { name: '发送', exact: true }).click()

    await expect(page.getByText('已收到的部分答复')).toBeVisible()
    await page.getByRole('button', { name: '停止生成' }).click()

    await expect(page.getByText('已停止生成', { exact: true })).toBeVisible()
    await expect(page.getByText('已收到的部分答复')).toBeVisible()
    await expect(page.getByRole('button', { name: '停止生成' })).toBeDisabled()
    await expect.poll(() => disconnected).toBe(true)
  } finally {
    await new Promise<void>((resolve) => server.close(() => resolve()))
  }
})

test('SSE error 事件显示明确错误并保留转人工入口，不伪造回答', async ({ page }) => {
  await gotoAiChat(page)
  await stubConversations(page)
  await page.route('**/api/v1/ai/chat*', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/event-stream; charset=utf-8',
      body: sseBody([
        { event: 'meta', data: { conversation_id: 103 } },
        { event: 'error', data: { message: '模型中转站不可用，请稍后重试或转人工咨询。' } },
      ]),
    })
  })

  await page.getByPlaceholder('输入你想了解的校园事务问题…').fill('宿舍怎么报修')
  await page.getByRole('button', { name: '发送', exact: true }).click()

  await expect(page.getByText('生成失败：模型中转站不可用，请稍后重试或转人工咨询。')).toBeVisible()
  await expect(page.getByText('生成失败', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '📝 转人工咨询' })).toBeVisible()
})
