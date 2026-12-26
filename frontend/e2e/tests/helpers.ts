import { randomUUID } from 'node:crypto'

import { expect, type APIRequestContext, type Locator, type Page } from '@playwright/test'

export const AUTH_URL = (process.env.E2E_AUTH_URL ?? 'http://127.0.0.1:5176').replace(/\/$/, '')
export const STUDENT_URL = (process.env.E2E_STUDENT_URL ?? 'http://127.0.0.1:5173').replace(/\/$/, '')
export const UNIT_URL = (process.env.E2E_UNIT_URL ?? 'http://127.0.0.1:5174').replace(/\/$/, '')
export const ADMIN_URL = (process.env.E2E_ADMIN_URL ?? 'http://127.0.0.1:5175').replace(/\/$/, '')
export const GATEWAY_URL = (process.env.E2E_GATEWAY_URL ?? 'http://127.0.0.1:8080').replace(/\/$/, '')

export const ADMIN_USERNAME = process.env.E2E_ADMIN_USERNAME ?? 'admin'
export const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? 'dev-seed-admin-password'
export const DEMO_PASSWORD = process.env.E2E_DEMO_PASSWORD ?? 'dev-seed-demo-password'

export function authHeaders(token: string): Record<string, string> {
  return {
    Authorization: `Bearer ${token}`,
    'Content-Type': 'application/json',
  }
}

export function uniqueKey(): string {
  return randomUUID()
}

export async function loginViaUnified(
  page: Page,
  username: string,
  password: string,
  role: 'student' | 'staff' | 'admin',
): Promise<void> {
  const targets = {
    student: { url: STUDENT_URL, path: '/public' },
    staff: { url: UNIT_URL, path: '/workbench' },
    admin: { url: ADMIN_URL, path: '/accounts' },
  } as const
  const target = targets[role]

  await page.goto(`${AUTH_URL}/login`)
  await page.getByPlaceholder('请输入账号').fill(username)
  await page.getByPlaceholder('请输入密码').fill(password)
  await page.getByRole('button', { name: '登录并进入工作台' }).click()
  const targetOrigin = new URL(target.url).origin
  await page.waitForURL(
    (url) => url.origin === targetOrigin && url.pathname === target.path,
    { timeout: 25_000 },
  )
  await page.waitForLoadState('domcontentloaded')
}

export async function apiLogin(
  request: APIRequestContext,
  username: string,
  password = DEMO_PASSWORD,
): Promise<string> {
  const response = await request.post(`${GATEWAY_URL}/api/v1/auth/login`, {
    data: { username, password },
  })
  const text = await response.text()
  expect(response.ok(), `登录 ${username} 失败：${response.status()} ${text}`).toBeTruthy()
  return (JSON.parse(text) as { access_token: string }).access_token
}

export interface CatalogItem {
  id: number
  code: string
  name: string
}

export interface Catalog {
  adminToken: string
  topics: CatalogItem[]
  units: CatalogItem[]
}

export async function getCatalog(request: APIRequestContext): Promise<Catalog> {
  const adminToken = await apiLogin(request, ADMIN_USERNAME, ADMIN_PASSWORD)
  const headers = authHeaders(adminToken)
  const [topicsResponse, unitsResponse] = await Promise.all([
    request.get(`${GATEWAY_URL}/api/v1/topics?page_size=100`, { headers }),
    request.get(`${GATEWAY_URL}/api/v1/units?page_size=100`, { headers }),
  ])
  expect(topicsResponse.ok()).toBeTruthy()
  expect(unitsResponse.ok()).toBeTruthy()
  const topics = (await topicsResponse.json()).items as CatalogItem[]
  const units = (await unitsResponse.json()).items as CatalogItem[]
  return { adminToken, topics, units }
}

export function catalogId(items: CatalogItem[], code: string): number {
  const item = items.find((entry) => entry.code === code)
  if (!item) {
    throw new Error(`目录中未找到编码为 ${code} 的数据`)
  }
  return item.id
}

export async function selectOption(
  page: Page,
  select: Locator,
  optionName: string,
): Promise<void> {
  await select.click()
  await page.getByRole('option', { name: optionName, exact: true }).click()
}

export interface ClosedConsultationOptions {
  student?: string
  staff?: string
  topicCode?: string
  unitCode?: string
  content: string
  progress?: string
  reply?: string
  visibility?: 'public' | 'restricted'
}

const STAFF_BY_UNIT: Record<string, string> = {
  jwc: 'staff01',
  xsc: 'staff02',
  hqglzx: 'staff03',
}

export async function createClosedConsultation(
  request: APIRequestContext,
  options: ClosedConsultationOptions,
): Promise<{ id: number; topicId: number; unitId: number; content: string }> {
  const catalog = await getCatalog(request)
  const topicCode = options.topicCode ?? 'jwsw'
  const unitCode = options.unitCode ?? 'jwc'
  const topicId = catalogId(catalog.topics, topicCode)
  const unitId = catalogId(catalog.units, unitCode)
  const studentToken = await apiLogin(
    request,
    options.student ?? 'student01',
    DEMO_PASSWORD,
  )
  const staffToken = await apiLogin(
    request,
    options.staff ?? STAFF_BY_UNIT[unitCode] ?? 'staff01',
    DEMO_PASSWORD,
  )

  const created = await request.post(`${GATEWAY_URL}/api/v1/consultations`, {
    headers: { ...authHeaders(studentToken), 'Idempotency-Key': uniqueKey() },
    data: {
      type: 'consultation',
      topic_id: topicId,
      unit_id: unitId,
      content: options.content,
      visibility: options.visibility ?? 'public',
      identity_visible_to_unit: false,
      phone_included: false,
      image_ids: [],
      confirm_visibility: true,
    },
  })
  const createdText = await created.text()
  expect(created.status(), `创建咨询失败：${createdText}`).toBe(201)
  const id = (JSON.parse(createdText) as { consultation_id: number }).consultation_id

  const claimed = await request.post(`${GATEWAY_URL}/api/v1/consultations/${id}/claim`, {
    headers: { ...authHeaders(staffToken), 'Idempotency-Key': uniqueKey() },
    data: {},
  })
  expect(claimed.status(), await claimed.text()).toBe(200)

  if (options.progress) {
    const progressed = await request.post(`${GATEWAY_URL}/api/v1/consultations/${id}/progress`, {
      headers: { ...authHeaders(staffToken), 'Idempotency-Key': uniqueKey() },
      data: { content: options.progress },
    })
    expect(progressed.status(), await progressed.text()).toBe(200)
  }

  const replied = await request.post(`${GATEWAY_URL}/api/v1/consultations/${id}/final-reply`, {
    headers: { ...authHeaders(staffToken), 'Idempotency-Key': uniqueKey() },
    data: { content: options.reply ?? '已核实并处理完成。' },
  })
  expect(replied.status(), await replied.text()).toBe(200)
  return { id, topicId, unitId, content: options.content }
}
