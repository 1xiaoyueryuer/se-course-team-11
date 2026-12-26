import { expect, test } from '@playwright/test'

import {
  ADMIN_PASSWORD,
  ADMIN_URL,
  ADMIN_USERNAME,
  DEMO_PASSWORD,
  STUDENT_URL,
  UNIT_URL,
  loginViaUnified,
} from './helpers'

const SCENARIOS = [
  {
    name: '学生端',
    username: 'student01',
    password: DEMO_PASSWORD,
    role: 'student' as const,
    baseUrl: STUDENT_URL,
    path: '/profile',
    markerSelector: 'h2:has-text("个人中心")',
    accessKey: 'se-student-access-token',
    refreshKey: 'se-student-refresh-token',
  },
  {
    name: '单位端',
    username: 'staff01',
    password: DEMO_PASSWORD,
    role: 'staff' as const,
    baseUrl: UNIT_URL,
    path: '/workbench',
    markerSelector: 'h2:has-text("本单位咨询")',
    accessKey: 'se-unit-access-token',
    refreshKey: 'se-unit-refresh-token',
  },
  {
    name: '管理员端',
    username: ADMIN_USERNAME,
    password: ADMIN_PASSWORD,
    role: 'admin' as const,
    baseUrl: ADMIN_URL,
    path: '/accounts',
    markerSelector: '.page-card .el-table',
    accessKey: 'se-admin-access-token',
    refreshKey: 'se-admin-refresh-token',
  },
]

for (const scenario of SCENARIOS) {
  test(`${scenario.name}访问令牌失效时自动刷新并重试原请求`, async ({ page }) => {
    await loginViaUnified(page, scenario.username, scenario.password, scenario.role)
    await page.goto(`${scenario.baseUrl}${scenario.path}`)
    await expect(page.locator(scenario.markerSelector)).toBeVisible()

    const before = await page.evaluate(
      ({ accessKey, refreshKey }) => ({
        access: sessionStorage.getItem(accessKey),
        refresh: sessionStorage.getItem(refreshKey),
      }),
      scenario,
    )
    expect(before.access).toBeTruthy()
    expect(before.refresh).toBeTruthy()

    // 模拟访问令牌过期：保留有效刷新令牌，路由守卫请求 /auth/me 时应自动刷新并重试。
    await page.evaluate(
      (accessKey) => sessionStorage.setItem(accessKey, 'expired.invalid.token'),
      scenario.accessKey,
    )
    await page.reload()
    await expect(page).toHaveURL(new RegExp(`${scenario.baseUrl.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}${scenario.path}$`))
    await expect(page.locator(scenario.markerSelector)).toBeVisible()

    const after = await page.evaluate(
      ({ accessKey, refreshKey }) => ({
        access: sessionStorage.getItem(accessKey),
        refresh: sessionStorage.getItem(refreshKey),
      }),
      scenario,
    )
    expect(after.access).not.toBe('expired.invalid.token')
    expect(after.access).toBeTruthy()
    // 刷新令牌一次性使用，成功后应轮换为新值。
    expect(after.refresh).toBeTruthy()
    expect(after.refresh).not.toBe(before.refresh)
  })
}

test('刷新令牌也失效时清理登录态并回到统一登录', async ({ page }) => {
  await loginViaUnified(page, 'student01', DEMO_PASSWORD, 'student')
  await page.goto(`${STUDENT_URL}/profile`)
  await expect(page.getByRole('heading', { name: '个人中心' })).toBeVisible()
  await page.evaluate(() => {
    sessionStorage.setItem('se-student-access-token', 'expired.invalid.token')
    sessionStorage.setItem('se-student-refresh-token', 'invalid-refresh-token')
  })
  await page.reload()
  await expect
    .poll(() => new URL(page.url()).pathname, { timeout: 20_000 })
    .toBe('/login')
})
