import { expect, test } from '@playwright/test'

import { ADMIN_PASSWORD, ADMIN_URL, ADMIN_USERNAME, loginViaUnified } from './helpers'

test('管理员统计报表展示督办历史统计口径', async ({ page }) => {
  await loginViaUnified(page, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await page.goto(`${ADMIN_URL}/analytics`)
  await expect(page.getByRole('heading', { name: '统计报表' })).toBeVisible()

  const strip = page.locator('.supervision')
  await expect(strip).toContainText('按督办记录创建时间统计，超时单量按咨询去重')
  await expect(strip).not.toContainText('待接入自动督办记录')
  await expect(strip.locator('b')).toHaveCount(2)
  await expect(strip.locator('b').nth(0)).toHaveText(/^\d+$/)
  await expect(strip.locator('b').nth(1)).toHaveText(/^\d+$/)

  await page.goto(`${ADMIN_URL}/calendar`)
  await expect(
    page.getByText('已预置 2026—2027 年国家法定节假日及调休安排，管理员设置优先。'),
  ).toBeVisible()
})
