import { expect, test } from '@playwright/test'

import {
  DEMO_PASSWORD,
  UNIT_URL,
  createClosedConsultation,
  loginViaUnified,
} from './helpers'

test('单位端列表可进入咨询详情且顶部导航滚动固定', async ({ page, request }) => {
  const suffix = Date.now().toString(36)
  const content = `E2E 单位详情 ${suffix}：${'教学楼走廊照明设备持续闪烁，影响晚自习与通行安全，请尽快安排检修并说明处理结果。'.repeat(3)}`
  const { id, content: createdContent } = await createClosedConsultation(request, {
    content,
    reply: '已安排维修人员完成检修。',
  })

  await loginViaUnified(page, 'staff01', DEMO_PASSWORD, 'staff')
  const row = page
    .locator('.el-table__row')
    .filter({ hasText: `E2E 单位详情 ${suffix}` })
  await expect(row).toBeVisible()
  await row.getByRole('link', { name: '查看详情' }).click()
  await expect(page).toHaveURL(`${UNIT_URL}/workbench/${id}`)
  await expect(page.getByRole('heading', { name: new RegExp(`咨询 #${id}`) })).toBeVisible()
  await expect(page.getByText(createdContent).first()).toBeVisible()
  await expect(page.getByRole('button', { name: '申请隐私处理' }).first()).toBeVisible()

  await page.setViewportSize({ width: 1200, height: 420 })
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  const header = await page.locator('.header').evaluate((element) => {
    const rect = element.getBoundingClientRect()
    return {
      top: rect.top,
      bottom: rect.bottom,
      position: getComputedStyle(element).position,
    }
  })
  expect(header.position).toBe('sticky')
  expect(header.top).toBe(0)
  expect(header.bottom).toBeGreaterThan(0)
})
