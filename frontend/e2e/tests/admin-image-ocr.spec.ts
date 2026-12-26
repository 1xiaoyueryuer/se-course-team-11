import { Buffer } from 'node:buffer'
import { randomUUID } from 'node:crypto'

import { expect, test } from '@playwright/test'

import {
  ADMIN_PASSWORD,
  ADMIN_URL,
  ADMIN_USERNAME,
  DEMO_PASSWORD,
  GATEWAY_URL,
  apiLogin,
  authHeaders,
  catalogId,
  getCatalog,
  loginViaUnified,
  uniqueKey,
} from './helpers'

test('图片打码弹窗通过 OCR 自动定位敏感文字区域', async ({ page, request }) => {
  const catalog = await getCatalog(request)
  const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
  const staffToken = await apiLogin(request, 'staff01', DEMO_PASSWORD)

  await loginViaUnified(page, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  const pngBase64 = await page.evaluate(() => {
    const canvas = document.createElement('canvas')
    canvas.width = 800
    canvas.height = 240
    const context = canvas.getContext('2d')
    if (!context) throw new Error('无法创建画布')
    context.fillStyle = '#ffffff'
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.fillStyle = '#000000'
    context.font = 'bold 64px Arial'
    context.fillText('PHONE 13912345678', 60, 140)
    return canvas.toDataURL('image/png').split(',')[1]
  })

  const uploaded = await request.post(`${GATEWAY_URL}/api/v1/images`, {
    headers: { Authorization: `Bearer ${studentToken}` },
    multipart: {
      file: {
        name: 'ocr-sensitive.png',
        mimeType: 'image/png',
        buffer: Buffer.from(pngBase64, 'base64'),
      },
    },
  })
  expect(uploaded.status(), await uploaded.text()).toBe(201)
  const imageId = ((await uploaded.json()) as { image_id: number }).image_id

  const suffix = randomUUID().slice(0, 8)
  const created = await request.post(`${GATEWAY_URL}/api/v1/consultations`, {
    headers: { ...authHeaders(studentToken), 'Idempotency-Key': uniqueKey() },
    data: {
      type: 'consultation',
      topic_id: catalogId(catalog.topics, 'jwsw'),
      unit_id: catalogId(catalog.units, 'jwc'),
      content: `E2E 图片 OCR 自动定位 ${suffix}：附件图片包含需遮挡的联系电话。`,
      visibility: 'public',
      identity_visible_to_unit: false,
      phone_included: false,
      image_ids: [imageId],
      confirm_visibility: true,
    },
  })
  expect(created.status(), await created.text()).toBe(201)
  const consultationId = ((await created.json()) as { consultation_id: number })
    .consultation_id

  const claimed = await request.post(
    `${GATEWAY_URL}/api/v1/consultations/${consultationId}/claim`,
    {
      headers: { ...authHeaders(staffToken), 'Idempotency-Key': uniqueKey() },
      data: {},
    },
  )
  expect(claimed.status(), await claimed.text()).toBe(200)
  const replied = await request.post(
    `${GATEWAY_URL}/api/v1/consultations/${consultationId}/final-reply`,
    {
      headers: { ...authHeaders(staffToken), 'Idempotency-Key': uniqueKey() },
      data: { content: '已核实附件图片并完成处理。' },
    },
  )
  expect(replied.status(), await replied.text()).toBe(200)

  await page.goto(`${ADMIN_URL}/sensitive-findings?tab=image`)
  const group = page.locator('.el-card').filter({ hasText: `#${consultationId}` })
  await expect(group).toBeVisible()
  await group.getByRole('button', { name: '系统内打码' }).click()
  const dialog = page.getByRole('dialog', { name: '图片打码（马赛克）' })
  await expect(dialog).toBeVisible()

  await expect(dialog.getByText(/OCR 自动定位到 \d+ 处疑似敏感文字/)).toBeVisible({
    timeout: 60_000,
  })
  expect(await dialog.locator('.mask-toolbar').innerText()).toMatch(/已框选 [1-9]\d* 处/)
  await dialog
    .getByPlaceholder('至少 4 个字，会写入时间线与前后版本记录')
    .fill('OCR 自动定位并遮挡联系方式')
  await dialog.getByRole('button', { name: '确认打码并更新公开版本' }).click()
  await expect(page.getByText('已生成遮挡副本并保存为公开版本，原图保持不变')).toBeVisible()

  const publicDetail = await request.get(
    `${GATEWAY_URL}/api/v1/public/consultations/${consultationId}`,
    { headers: authHeaders(studentToken) },
  )
  expect(publicDetail.status()).toBe(200)
  const publicBody = (await publicDetail.json()) as {
    redacted: boolean
    images: Array<{ redacted: boolean }>
  }
  expect(publicBody.redacted).toBe(true)
  expect(publicBody.images[0].redacted).toBe(true)
})
