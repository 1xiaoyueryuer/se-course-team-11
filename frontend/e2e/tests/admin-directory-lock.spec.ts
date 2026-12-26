import { randomUUID } from 'node:crypto'

import { expect, test } from '@playwright/test'

import {
  ADMIN_PASSWORD,
  ADMIN_URL,
  ADMIN_USERNAME,
  GATEWAY_URL,
  authHeaders,
  getCatalog,
  loginViaUnified,
} from './helpers'

test('管理员编辑单位遇到并发修改时提示刷新且不覆盖新值', async ({ page, request }) => {
  const catalog = await getCatalog(request)
  const suffix = randomUUID().slice(0, 8)
  const unitCode = `e2e-lock-${suffix}`
  const unitName = `E2E并发单位${suffix}`
  const created = await request.post(`${GATEWAY_URL}/api/v1/units`, {
    headers: authHeaders(catalog.adminToken),
    data: {
      code: unitCode,
      name: unitName,
      kind: 'department',
      description: '初始职责说明',
      sort_order: 999,
      reason: 'E2E 创建乐观锁校验单位',
    },
  })
  expect(created.status(), await created.text()).toBe(201)
  const unit = (await created.json()) as { id: number; row_version: number }
  expect(unit.row_version).toBe(1)

  await loginViaUnified(page, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await page.goto(`${ADMIN_URL}/directory`)
  const pane = page.locator('#pane-units')
  await pane.getByPlaceholder('名称或编码').fill(unitCode)
  await pane.getByRole('button', { name: '查询' }).click()
  const row = pane.locator('.el-table__row').filter({ hasText: unitName })
  await expect(row).toHaveCount(1)

  await row.getByRole('button', { name: '编辑' }).click()
  const dialog = page.getByRole('dialog', { name: '编辑单位' })
  await expect(dialog).toBeVisible()
  const nameInput = dialog.locator('.el-form-item').filter({ hasText: '名称' }).locator('input')
  await expect(nameInput).toHaveValue(unitName)
  await nameInput.fill(`${unitName}前端旧表单`)
  await dialog.getByPlaceholder('至少 4 个字，会记入审计').fill('E2E 并发修改单位名称')

  const concurrentText = `并发修改后的职责说明${suffix}`
  const concurrent = await request.patch(`${GATEWAY_URL}/api/v1/units/${unit.id}`, {
    headers: authHeaders(catalog.adminToken),
    data: {
      description: concurrentText,
      expected_version: unit.row_version,
      reason: 'E2E 模拟另一位管理员并发修改职责',
    },
  })
  expect(concurrent.status(), await concurrent.text()).toBe(200)

  await dialog.getByRole('button', { name: '保存' }).click()
  await expect(page.getByText('数据已被其他人修改，请刷新后重试')).toBeVisible()
  await expect(dialog).toBeHidden()
  await expect(row).toContainText(concurrentText)

  const detail = await request.get(`${GATEWAY_URL}/api/v1/units/${unit.id}`, {
    headers: authHeaders(catalog.adminToken),
  })
  expect(detail.ok()).toBeTruthy()
  const latest = (await detail.json()) as {
    name: string
    description: string
    row_version: number
  }
  expect(latest.name).toBe(unitName)
  expect(latest.description).toBe(concurrentText)
  expect(latest.row_version).toBe(2)
})
