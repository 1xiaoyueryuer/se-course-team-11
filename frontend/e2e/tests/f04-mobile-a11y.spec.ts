import { randomUUID } from 'node:crypto'

import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Locator, type Page } from '@playwright/test'

import {
  ADMIN_PASSWORD,
  ADMIN_URL,
  ADMIN_USERNAME,
  AUTH_URL,
  DEMO_PASSWORD,
  GATEWAY_URL,
  UNIT_URL,
  apiLogin,
  authHeaders,
  catalogId,
  createClosedConsultation,
  getCatalog,
  loginViaUnified,
  uniqueKey,
} from './helpers'

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }))
  expect(
    metrics.scrollWidth,
    `页面出现横向溢出：scrollWidth=${metrics.scrollWidth}, clientWidth=${metrics.clientWidth}`,
  ).toBeLessThanOrEqual(metrics.clientWidth + 1)
}

async function expectDialogFitsViewport(page: Page, dialog: Locator): Promise<void> {
  await expect(dialog).toBeVisible()
  const box = await dialog.boundingBox()
  const viewport = page.viewportSize()
  expect(box).not.toBeNull()
  expect(viewport).not.toBeNull()
  if (!box || !viewport) return
  expect(box.x).toBeGreaterThanOrEqual(0)
  expect(box.x + box.width).toBeLessThanOrEqual(viewport.width + 1)
}

async function expectNoA11yViolations(page: Page, label: string): Promise<void> {
  await page.waitForLoadState('networkidle')
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  const summary = results.violations
    .map((violation) => {
      const targets = violation.nodes
        .slice(0, 4)
        .map((node) => node.target.join(' '))
        .join(' | ')
      return `${violation.id} (${violation.impact}): ${targets}`
    })
    .join('\n')
  expect(results.violations, `${label} 无障碍违规：\n${summary}`).toEqual([])
}

async function createPendingConsultation(
  request: any,
  studentToken: string,
  content: string,
): Promise<number> {
  const catalog = await getCatalog(request)
  const response = await request.post(`${GATEWAY_URL}/api/v1/consultations`, {
    headers: { ...authHeaders(studentToken), 'Idempotency-Key': uniqueKey() },
    data: {
      type: 'consultation',
      topic_id: catalogId(catalog.topics, 'jwsw'),
      unit_id: catalogId(catalog.units, 'jwc'),
      content,
      visibility: 'restricted',
      identity_visible_to_unit: true,
      phone_included: false,
      image_ids: [],
      confirm_visibility: true,
    },
  })
  expect(response.status(), await response.text()).toBe(201)
  return ((await response.json()) as { consultation_id: number }).consultation_id
}

test.describe('F04 移动端适配', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })

  test('移动端单位端可完成认领、进展、答复与标记常见问题主流程', async ({
    page,
    request,
  }) => {
    const catalog = await getCatalog(request)
    const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
    const suffix = randomUUID().slice(0, 8)
    const content = `E2E 移动办理 ${suffix}：教学楼走廊照明持续闪烁，请后勤尽快安排检修并反馈处理结果。`
    const created = await request.post(`${GATEWAY_URL}/api/v1/consultations`, {
      headers: { ...authHeaders(studentToken), 'Idempotency-Key': uniqueKey() },
      data: {
        type: 'consultation',
        topic_id: catalogId(catalog.topics, 'jwsw'),
        unit_id: catalogId(catalog.units, 'jwc'),
        content,
        visibility: 'public',
        identity_visible_to_unit: false,
        phone_included: false,
        image_ids: [],
        confirm_visibility: true,
      },
    })
    expect(created.status(), await created.text()).toBe(201)
    const consultationId = ((await created.json()) as { consultation_id: number })
      .consultation_id
    const internalProgress = '内部记录：已联系后勤维修班组，确认次日上门。'
    const publicProgress = '已联系维修班组，预计次日上门处理。'
    const internalReply = '内部答复：已更换故障灯管并完成线路复测。'
    const publicReply = '已更换故障灯管并完成线路检查，照明恢复正常。'

    await loginViaUnified(page, 'staff01', DEMO_PASSWORD, 'staff')
    await expect(page).toHaveURL(`${UNIT_URL}/workbench`)
    await expect(page.getByRole('heading', { name: '本单位咨询' })).toBeVisible()
    await expectNoHorizontalOverflow(page)

    const keyword = page.getByPlaceholder('搜索正文或主题')
    await keyword.fill(suffix)
    await keyword.press('Enter')
    const row = page.locator('.el-table__row').filter({ hasText: suffix })
    await expect(row).toBeVisible()
    await row.getByRole('link', { name: '查看详情' }).click()
    await expect(page).toHaveURL(`${UNIT_URL}/workbench/${consultationId}`)
    await expect(
      page.getByRole('heading', { name: new RegExp(`咨询 #${consultationId}`) }),
    ).toBeVisible()
    await expectNoHorizontalOverflow(page)

    await page.getByRole('button', { name: '认领' }).click()
    await expect(page.locator('.detail-heading .el-tag')).toContainText('办理中')
    await expect(page.getByRole('button', { name: '发布进展' })).toBeVisible()

    await page.getByRole('button', { name: '发布进展' }).click()
    await page.getByRole('textbox', { name: /进展内容/ }).fill(internalProgress)
    await page.getByRole('textbox', { name: /公开版本/ }).fill(publicProgress)
    await page.getByRole('button', { name: '发布', exact: true }).click()
    await expect(page.getByText(internalProgress).first()).toBeVisible()
    await expect(page.getByRole('textbox', { name: /进展内容/ })).toHaveCount(0)
    await expectNoHorizontalOverflow(page)

    await page.getByRole('button', { name: '最终答复' }).click()
    await page.getByRole('textbox', { name: /答复正文/ }).fill(internalReply)
    await page.getByRole('textbox', { name: /公开版本/ }).fill(publicReply)
    await page.getByRole('button', { name: '提交答复并办结' }).click()
    await expect(page.locator('.detail-heading .el-tag')).toContainText('已办结')
    await expect(page.getByText(publicReply).first()).toBeVisible()

    // 繁体“標”文案已统一为“标记”。
    await expect(page.getByRole('button', { name: '标记常见问题' })).toBeVisible()
    await page.getByRole('button', { name: '标记常见问题' }).click()
    await page.getByPlaceholder('申请原因').fill('E2E 移动端申请标记常见问题')
    await page.getByRole('button', { name: '提交申请' }).click()
    await expect(page.getByPlaceholder('申请原因')).toHaveCount(0)

    await page.getByRole('button', { name: '申请隐私处理' }).click()
    const privacyDialog = page.getByRole('dialog', { name: '申请隐私处理' })
    await expectDialogFitsViewport(page, privacyDialog)
    await privacyDialog.getByRole('button', { name: '取消' }).click()
    await expectNoHorizontalOverflow(page)

    const publicDetail = await request.get(
      `${GATEWAY_URL}/api/v1/public/consultations/${consultationId}`,
      { headers: authHeaders(studentToken) },
    )
    expect(publicDetail.status()).toBe(200)
    const publicBody = (await publicDetail.json()) as {
      answer: string
      events: Array<{ event_type: string; text: string }>
    }
    expect(publicBody.answer).toBe(publicReply)
    expect(
      publicBody.events.some(
        (event) => event.event_type === 'progress' && event.text === publicProgress,
      ),
    ).toBe(true)
    const publicText = JSON.stringify(publicBody)
    expect(publicText).not.toContain(internalProgress)
    expect(publicText).not.toContain(internalReply)
  })

  test('移动端管理端咨询处置与常见问题审批页面可浏览并打开弹窗', async ({
    page,
    request,
  }) => {
    const suffix = randomUUID().slice(0, 8)
    const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
    const staffToken = await apiLogin(request, 'staff01', DEMO_PASSWORD)
    const pendingId = await createPendingConsultation(
      request,
      studentToken,
      `E2E 移动管理端 ${suffix}：该咨询用于验证移动端咨询列表与详情布局适配。`,
    )
    const closed = await createClosedConsultation(request, {
      content: `E2E 移动 FAQ ${suffix}：该咨询用于验证移动端常见问题审批页布局。`,
      reply: '已答复并处理完成。',
    })
    const nomination = await request.post(`${GATEWAY_URL}/api/v1/faq/nominations`, {
      headers: { ...authHeaders(staffToken), 'Idempotency-Key': uniqueKey() },
      data: {
        consultation_id: closed.id,
        reason: `E2E 移动端 FAQ 申请 ${suffix}`,
      },
    })
    expect(nomination.status(), await nomination.text()).toBe(201)

    await loginViaUnified(page, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
    await page.goto(`${ADMIN_URL}/consultations`)
    await expect(page.getByRole('heading', { name: '咨询处置' })).toBeVisible()
    await expectNoHorizontalOverflow(page)
    await page.getByRole('link', { name: `#${pendingId}`, exact: true }).first().click()
    await expect(
      page.getByRole('heading', { name: new RegExp(`咨询 #${pendingId}`) }),
    ).toBeVisible()
    await expectNoHorizontalOverflow(page)

    await page.getByRole('button', { name: '直接更新原文与公开设置' }).click()
    const updateDialog = page.getByRole('dialog', { name: '直接更新原文与公开设置' })
    await expectDialogFitsViewport(page, updateDialog)
    await updateDialog.getByRole('button', { name: '取消' }).click()

    await page.goto(`${ADMIN_URL}/faq-approvals`)
    await expect(page.getByRole('heading', { name: '常见问题审批' })).toBeVisible()
    await expectNoHorizontalOverflow(page)
    const faqRow = page.locator('.el-table__row').filter({ hasText: `咨询 #${closed.id}` })
    await expect(faqRow).toBeVisible()
    await faqRow.getByRole('button', { name: '同意', exact: true }).click()
    const approveDialog = page.getByRole('dialog', { name: '同意标记为常见问题' })
    await expectDialogFitsViewport(page, approveDialog)
    await approveDialog.getByRole('button', { name: '取消' }).click()
  })
})

test('键盘可从跳过链接进入主内容并用链接／回车导航', async ({ page, context }) => {
  await loginViaUnified(page, 'staff01', DEMO_PASSWORD, 'staff')
  await page.goto('about:blank')
  await page.goto(`${UNIT_URL}/workbench`)
  await expect(page.getByRole('heading', { name: '本单位咨询' })).toBeVisible()

  await page.keyboard.press('Tab')
  const skipLink = page.locator('.skip-link')
  await expect(skipLink).toBeFocused()
  await expect(skipLink).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(page.locator('#main-content')).toBeFocused()

  await page.goto('about:blank')
  await page.goto(`${UNIT_URL}/workbench`)
  await expect(page.getByRole('heading', { name: '本单位咨询' })).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(skipLink).toBeFocused()
  await page.keyboard.press('Tab')
  const workbenchLink = page.getByRole('link', { name: '工作台' })
  await expect(workbenchLink).toBeFocused()
  const outlineStyle = await workbenchLink.evaluate(
    (element) => getComputedStyle(element).outlineStyle,
  )
  expect(outlineStyle).not.toBe('none')
  await page.keyboard.press('Tab')
  const messagesLink = page.getByRole('link', { name: /消息中心/ })
  await expect(messagesLink).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(`${UNIT_URL}/messages`)
  await expect(page.getByRole('heading', { name: '消息中心' })).toBeVisible()

  await page.goto(`${UNIT_URL}/workbench`)
  const searchInput = page.getByPlaceholder('搜索正文或主题')
  await searchInput.focus()
  await searchInput.fill('__E2E_无匹配关键字__')
  await searchInput.press('Enter')
  await expect(page.locator('.el-table__empty-text')).toContainText('暂无数据')

  const adminPage = await context.newPage()
  await loginViaUnified(adminPage, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await adminPage.goto('about:blank')
  await adminPage.goto(`${ADMIN_URL}/accounts`)
  await expect(adminPage.locator('.page-card, .el-table').first()).toBeVisible()
  await adminPage.keyboard.press('Tab')
  await expect(adminPage.locator('.skip-link')).toBeFocused()
  await adminPage.keyboard.press('Tab')
  await expect(adminPage.getByRole('link', { name: '咨询处置' })).toBeFocused()
  await adminPage.getByRole('link', { name: '常见问题审批' }).focus()
  await adminPage.keyboard.press('Enter')
  await expect(adminPage).toHaveURL(`${ADMIN_URL}/faq-approvals`)
  await adminPage.close()
})

test('F04 关键页面通过自动化无障碍扫描', async ({ page, context, request }) => {
  const suffix = randomUUID().slice(0, 8)
  const closed = await createClosedConsultation(request, {
    content: `E2E 无障碍扫描 ${suffix}：宿舍网络端口松动，请安排检修并说明处理结果。`,
    reply: '已安排检修并恢复网络。',
  })

  await page.goto(`${AUTH_URL}/login`)
  await expect(page.getByRole('heading', { name: '登录校园事务通' })).toBeVisible()
  await expectNoA11yViolations(page, '统一登录页')

  await loginViaUnified(page, 'staff01', DEMO_PASSWORD, 'staff')
  await page.goto(`${UNIT_URL}/workbench`)
  await expect(page.getByRole('heading', { name: '本单位咨询' })).toBeVisible()
  await expectNoA11yViolations(page, '单位端工作台')

  await page.goto(`${UNIT_URL}/workbench/${closed.id}`)
  await expect(
    page.getByRole('heading', { name: new RegExp(`咨询 #${closed.id}`) }),
  ).toBeVisible()
  await expectNoA11yViolations(page, '单位端咨询详情')

  await page.goto(`${UNIT_URL}/messages`)
  await expect(page.getByRole('heading', { name: '消息中心' })).toBeVisible()
  await expectNoA11yViolations(page, '单位端消息中心')

  const adminPage = await context.newPage()
  await loginViaUnified(adminPage, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await adminPage.goto(`${ADMIN_URL}/consultations`)
  await expect(adminPage.getByRole('heading', { name: '咨询处置' })).toBeVisible()
  await expectNoA11yViolations(adminPage, '管理员端咨询处置列表')

  await adminPage.goto(`${ADMIN_URL}/consultations/${closed.id}`)
  await expect(
    adminPage.getByRole('heading', { name: new RegExp(`咨询 #${closed.id}`) }),
  ).toBeVisible()
  await expectNoA11yViolations(adminPage, '管理员端咨询详情')

  await adminPage.goto(`${ADMIN_URL}/faq-approvals`)
  await expect(adminPage.getByRole('heading', { name: '常见问题审批' })).toBeVisible()
  await expectNoA11yViolations(adminPage, '管理员端常见问题审批')
  await adminPage.close()
})
