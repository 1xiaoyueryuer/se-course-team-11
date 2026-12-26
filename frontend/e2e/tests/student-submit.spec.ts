import { randomUUID } from 'node:crypto'

import { expect, test } from '@playwright/test'

import {
  ADMIN_PASSWORD,
  AUTH_URL,
  DEMO_PASSWORD,
  GATEWAY_URL,
  STUDENT_URL,
  apiLogin,
  authHeaders,
  catalogId,
  getCatalog,
  loginViaUnified,
  selectOption,
  uniqueKey,
} from './helpers'

test('选择主题后只显示关联单位，并能提交咨询', async ({ page, request }) => {
  const catalog = await getCatalog(request)
  const suffix = randomUUID().slice(0, 8)
  const emptyTopicCode = `e2e-${suffix}`
  const emptyTopicName = `E2E空关联主题${suffix}`
  const createdTopic = await request.post(`${GATEWAY_URL}/api/v1/topics`, {
    headers: authHeaders(catalog.adminToken),
    data: {
      code: emptyTopicCode,
      name: emptyTopicName,
      description: 'E2E 无关联主题',
      sort_order: 999,
      reason: 'E2E 创建无关联主题用于校验空状态',
    },
  })
  expect(createdTopic.status(), await createdTopic.text()).toBe(201)

  // 后端校验：提交未启用关联的主题—单位组合应返回 422 与 field_errors.unit_id。
  const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
  const mismatched = await request.post(`${GATEWAY_URL}/api/v1/consultations`, {
    headers: { ...authHeaders(studentToken), 'Idempotency-Key': uniqueKey() },
    data: {
      type: 'consultation',
      topic_id: catalogId(catalog.topics, 'jwsw'),
      unit_id: catalogId(catalog.units, 'hqglzx'),
      content: 'E2E 校验主题与单位没有启用关联时提交应被拒绝。',
      visibility: 'restricted',
      identity_visible_to_unit: false,
      phone_included: false,
      image_ids: [],
      confirm_visibility: true,
    },
  })
  expect(mismatched.status(), await mismatched.text()).toBe(422)
  const mismatchedBody = (await mismatched.json()) as {
    code: string
    field_errors?: Record<string, string>
  }
  expect(mismatchedBody.code).toBe('VALIDATION_FAILED')
  expect(mismatchedBody.field_errors?.unit_id).toBeTruthy()

  await loginViaUnified(page, 'student01', DEMO_PASSWORD, 'student')
  await page.getByRole('menuitem', { name: '发起咨询' }).click()
  await expect(page).toHaveURL(`${STUDENT_URL}/submit`)

  const topicSelect = page.locator('.el-form .el-select').nth(0)
  const unitSelect = page.locator('.el-form .el-select').nth(1)
  await expect(unitSelect).toContainText('请先选择主题')
  await expect(unitSelect.locator('input')).toBeDisabled()

  await selectOption(page, topicSelect, 'jwsw｜教务事务')
  await expect(unitSelect.locator('input')).toBeEnabled()
  await unitSelect.click()
  const visibleOptions = page.locator('.el-select-dropdown [role="option"]:visible')
  await expect(visibleOptions).toHaveCount(1)
  await expect(visibleOptions.first()).toContainText('教务处')
  await page.getByRole('option', { name: '教务处', exact: true }).click()

  // 切换主题后已选单位应清空，只显示新主题的关联单位。
  await selectOption(page, topicSelect, 'tsgfw｜图书馆服务')
  await expect(unitSelect).toContainText('选择受理单位')
  await unitSelect.click()
  const libraryOptions = page.locator('.el-select-dropdown [role="option"]:visible')
  await expect(libraryOptions).toHaveCount(1)
  await expect(libraryOptions.first()).toContainText('图书馆（期刊中心）')
  await libraryOptions.first().click()

  // 无启用关联的主题显示空状态与配置提示。
  await selectOption(page, topicSelect, `${emptyTopicCode}｜${emptyTopicName}`)
  await expect(unitSelect).toContainText('该主题暂无可受理单位')
  await expect(page.getByText('该主题暂未配置可受理单位')).toBeVisible()

  // 重新选择有关联主题并提交咨询。
  await selectOption(page, topicSelect, 'jwsw｜教务事务')
  await expect(unitSelect.locator('input')).toBeEnabled()
  await selectOption(page, unitSelect, '教务处')

  const content = `E2E 主题单位联动测试 ${suffix}：请协助核对成绩单打印事宜。`
  await page.locator('textarea').fill(content)
  const confirmCheckbox = page
    .locator('.el-checkbox')
    .filter({ hasText: '我已确认公开范围' })
  await confirmCheckbox.click()
  await expect(confirmCheckbox).toHaveClass(/is-checked/)
  await page.getByRole('button', { name: '提交', exact: true }).click()
  await page.waitForURL(new RegExp(`^${STUDENT_URL}/mine/\\d+$`), { timeout: 20_000 })
  await expect(page.getByText(content).first()).toBeVisible()
})

test('统一登录入口有效且管理员登录跳转至管理员端', async ({ page }) => {
  await page.goto(`${AUTH_URL}/login`)
  await expect(page.getByRole('heading', { name: '登录校园事务通' })).toBeVisible()
  await loginViaUnified(page, 'admin', ADMIN_PASSWORD, 'admin')
})
