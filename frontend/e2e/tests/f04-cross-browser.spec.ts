import { expect, test } from '@playwright/test'

import {
  ADMIN_PASSWORD,
  ADMIN_URL,
  ADMIN_USERNAME,
  DEMO_PASSWORD,
  UNIT_URL,
  loginViaUnified,
} from './helpers'

test('跨浏览器冒烟：单位端工作台、消息中心与管理员端处置／FAQ 页面可访问', async ({
  page,
  context,
}) => {
  await loginViaUnified(page, 'staff01', DEMO_PASSWORD, 'staff')
  await expect(page.getByRole('heading', { name: '本单位咨询' })).toBeVisible()
  await expect(page.getByRole('link', { name: '工作台' })).toBeVisible()

  await page.getByRole('link', { name: /消息中心/ }).click()
  await expect(page).toHaveURL(`${UNIT_URL}/messages`)
  await expect(page.getByRole('heading', { name: '消息中心' })).toBeVisible()

  const adminPage = await context.newPage()
  await loginViaUnified(adminPage, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await adminPage.goto(`${ADMIN_URL}/consultations`)
  await expect(adminPage.getByRole('heading', { name: '咨询处置' })).toBeVisible()
  await expect(adminPage.getByRole('link', { name: '常见问题审批' })).toBeVisible()
  await adminPage.goto(`${ADMIN_URL}/faq-approvals`)
  await expect(adminPage.getByRole('heading', { name: '常见问题审批' })).toBeVisible()
  await adminPage.close()
})
