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
  selectOption,
} from './helpers'

test('管理员可维护主题—单位关联，过滤已有关联并允许重新启用停用组合', async ({ page, request }) => {
  const catalog = await getCatalog(request)
  const suffix = randomUUID().slice(0, 8)
  const topicCode = `e2e-assoc-${suffix}`
  const topicName = `E2E关联主题${suffix}`
  const createdTopic = await request.post(`${GATEWAY_URL}/api/v1/topics`, {
    headers: authHeaders(catalog.adminToken),
    data: {
      code: topicCode,
      name: topicName,
      description: 'E2E 主题—单位关联测试主题',
      sort_order: 998,
      reason: 'E2E 创建主题—单位关联测试主题',
    },
  })
  expect(createdTopic.status(), await createdTopic.text()).toBe(201)

  await loginViaUnified(page, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await page.goto(`${ADMIN_URL}/directory`)
  await page.getByRole('tab', { name: '主题—单位关联' }).click()
  const pane = page.locator('#pane-associations')
  await expect(pane.getByText('主题名称')).toBeVisible()

  // 先按新建主题筛选，确保新建的关联位于当前页。
  await selectOption(page, pane.locator('.el-select').nth(0), topicName)
  const row = pane
    .locator('.el-table__row')
    .filter({ hasText: '图书馆（期刊中心）' })
    .filter({ hasText: topicName })
  await expect(row).toHaveCount(0)

  // 新建主题—单位关联。
  await pane.getByRole('button', { name: '新建关联' }).click()
  const createDialog = page.getByRole('dialog', { name: '新建主题—单位关联' })
  await expect(createDialog).toBeVisible()
  await selectOption(page, createDialog.locator('.el-select').nth(0), topicName)
  await selectOption(page, createDialog.locator('.el-select').nth(1), '图书馆（期刊中心）（部门）')
  await createDialog.getByRole('textbox', { name: /原因/ }).fill('E2E 新建主题单位关联')
  await createDialog.getByRole('button', { name: '保存' }).click()
  await expect(page.getByText('关联已创建并启用')).toBeVisible()
  await expect(row).toBeVisible()
  await expect(row).toContainText('启用')

  // 新建关联时单位下拉应把该主题已启用的组合标注为“已关联”并禁用，不能再选中。
  await pane.getByRole('button', { name: '新建关联' }).click()
  await expect(createDialog).toBeVisible()
  await selectOption(page, createDialog.locator('.el-select').nth(0), topicName)
  await expect(createDialog.getByText('已启用关联的单位已禁用')).toBeVisible()
  await createDialog.locator('.el-select').nth(1).click()
  const linkedOption = page
    .locator('.el-select-dropdown [role="option"]:visible')
    .filter({ hasText: '图书馆（期刊中心）（部门）（已关联）' })
  await expect(linkedOption).toHaveCount(1)
  await expect(linkedOption).toHaveClass(/is-disabled/)
  await page.keyboard.press('Escape')
  await createDialog.getByRole('button', { name: '取消' }).click()
  await expect(createDialog).toBeHidden()

  // 停用后默认列表隐藏，勾选“包含停用关联”后可见。
  await row.getByRole('button', { name: '停用' }).click()
  const disableBox = page.locator('.el-message-box')
  await expect(disableBox).toBeVisible()
  await disableBox.locator('input').fill('E2E 停用主题单位关联')
  await disableBox.locator('.el-button--primary').click()
  await expect(row).toHaveCount(0)

  await pane.locator('.el-checkbox').filter({ hasText: '包含停用关联' }).click()
  await expect(row).toBeVisible()
  await expect(row).toContainText('停用')

  // 已停用的组合允许重新选择，并在保存后恢复启用。
  await pane.getByRole('button', { name: '新建关联' }).click()
  await expect(createDialog).toBeVisible()
  await selectOption(page, createDialog.locator('.el-select').nth(0), topicName)
  await expect(createDialog.getByText('已停用的关联重新保存后会恢复启用')).toBeVisible()
  await createDialog.locator('.el-select').nth(1).click()
  const inactiveOption = page
    .locator('.el-select-dropdown [role="option"]:visible')
    .filter({ hasText: '图书馆（期刊中心）（部门）（已停用，保存将启用）' })
  await expect(inactiveOption).toHaveCount(1)
  await expect(inactiveOption).not.toHaveClass(/is-disabled/)
  await inactiveOption.click()
  await createDialog.getByRole('textbox', { name: /原因/ }).fill('E2E 重新启用主题单位关联')
  await createDialog.getByRole('button', { name: '保存' }).click()
  await expect(page.getByText('关联已重新启用')).toBeVisible()
  await expect(row).toContainText('启用')
  await expect(row.getByRole('button', { name: '停用' })).toBeVisible()
})
