import { expect, test } from '@playwright/test'

import {
  DEMO_PASSWORD,
  STUDENT_URL,
  loginViaUnified,
} from './helpers'

test('学生个人中心身份类别只读，可通过弹窗修改手机号', async ({ page }) => {
  await loginViaUnified(page, 'student01', DEMO_PASSWORD, 'student')
  await page.goto(`${STUDENT_URL}/profile`)
  const profile = page.locator('.profile-card')
  await expect(profile.getByText('本科生')).toBeVisible()
  await expect(profile.locator('.el-select')).toHaveCount(0)
  const phoneRow = profile.locator('.phone-row')
  await expect(phoneRow).toContainText('13900000001')

  await phoneRow.getByRole('button', { name: '修改', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '修改手机号' })
  await expect(dialog).toBeVisible()
  const inputs = dialog.locator('input')
  await expect(inputs.nth(0)).toHaveValue('13900000001')
  const suffix = Date.now().toString().slice(-8)
  const newPhone = `139${suffix}`

  await inputs.nth(1).fill(newPhone)
  const mismatchPhone = `${newPhone.slice(0, -1)}${newPhone.endsWith('9') ? '8' : '9'}`
  await inputs.nth(2).fill(mismatchPhone)
  await dialog.getByRole('button', { name: '确认修改' }).click()
  await expect(dialog.getByText('两次输入的手机号不一致')).toBeVisible()

  await inputs.nth(2).fill(newPhone)
  await dialog.getByRole('button', { name: '确认修改' }).click()
  await expect(page.getByText('手机号已修改')).toBeVisible()
  await expect(phoneRow).toContainText(newPhone)

  await page.reload()
  await expect(page.locator('.phone-row')).toContainText(newPhone)

  // 恢复种子手机号，避免影响同一轮其他用例。
  await page.locator('.phone-row').getByRole('button', { name: '修改', exact: true }).click()
  const restoreDialog = page.getByRole('dialog', { name: '修改手机号' })
  const restoreInputs = restoreDialog.locator('input')
  await restoreInputs.nth(1).fill('13900000001')
  await restoreInputs.nth(2).fill('13900000001')
  await restoreDialog.getByRole('button', { name: '确认修改' }).click()
  await expect(page.locator('.phone-row')).toContainText('13900000001')
})
