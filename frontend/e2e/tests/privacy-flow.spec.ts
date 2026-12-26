import { expect, test } from '@playwright/test'

import {
  ADMIN_PASSWORD,
  ADMIN_USERNAME,
  ADMIN_URL,
  DEMO_PASSWORD,
  GATEWAY_URL,
  STUDENT_URL,
  UNIT_URL,
  apiLogin,
  authHeaders,
  createClosedConsultation,
  loginViaUnified,
} from './helpers'

test('学生提交打码申请，管理员审批后公开正文更新', async ({
  page,
  browser,
  request,
}) => {
  const suffix = Date.now().toString(36)
  const originalContent = `E2E 隐私测试 ${suffix}：宿舍空调故障，联系电话 13900000001，请尽快处理。`
  const redactedContent = `E2E 隐私测试 ${suffix}：宿舍空调故障，联系方式已隐去，请尽快处理。`
  const { id, content } = await createClosedConsultation(request, {
    content: originalContent,
    reply: '已安排维修并处理完成。',
  })
  const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
  const me = await request.get(`${GATEWAY_URL}/api/v1/auth/me`, {
    headers: authHeaders(studentToken),
  })
  const requesterName = ((await me.json()) as { display_name: string }).display_name

  await loginViaUnified(page, 'student01', DEMO_PASSWORD, 'student')
  await page.goto(`${STUDENT_URL}/mine/${id}`)
  const privacyCard = page.locator('.el-card').filter({ hasText: '隐私处理申请' })
  await expect(privacyCard).toBeVisible()
  await expect(privacyCard.getByRole('button', { name: '申请隐私处理' })).toBeEnabled()
  await privacyCard.getByRole('button', { name: '申请隐私处理' }).click()

  const requestDialog = page.getByRole('dialog', { name: '申请隐私处理' })
  await expect(requestDialog).toBeVisible()
  await expect(requestDialog.getByRole('radio', { name: '申请打码' })).toBeChecked()
  await requestDialog.locator('textarea').fill('公开正文包含联系电话需要打码')
  await requestDialog.getByRole('button', { name: '提交申请' }).click()

  await expect(privacyCard.getByText('已有待审批的隐私处理申请，请等待管理员处理。')).toBeVisible()
  await expect(privacyCard.getByRole('button', { name: '申请隐私处理' })).toBeDisabled()
  await expect(privacyCard.getByText('待审批', { exact: true })).toBeVisible()
  await expect(privacyCard.getByText('公开正文包含联系电话需要打码')).toBeVisible()

  const adminPage = await browser.newPage()
  await loginViaUnified(adminPage, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await adminPage.goto(`${ADMIN_URL}/sensitive-findings?tab=privacy`)
  const row = adminPage
    .locator('#pane-privacy .el-table__row')
    .filter({ hasText: `咨询 #${id}` })
  await expect(row).toBeVisible()
  await expect(row).toContainText(requesterName)
  await row.getByRole('button', { name: '通过' }).click()

  const decisionDialog = adminPage.getByRole('dialog', { name: '通过：申请打码' })
  await expect(decisionDialog).toBeVisible()
  const redactedBox = decisionDialog.getByRole('textbox', {
    name: /遮挡后的公开版本正文/,
  })
  await expect(redactedBox).not.toHaveValue(content)
  await expect(redactedBox).toHaveValue(/139\*\*\*\*0001/)
  await expect(
    decisionDialog.getByRole('textbox', { name: /遮挡后的最终答复/ }),
  ).toHaveValue('已安排维修并处理完成。')
  await redactedBox.fill(redactedContent)
  await decisionDialog.getByRole('textbox', { name: /审批意见/ }).fill('同意打码并隐去联系电话')
  await decisionDialog.getByRole('button', { name: '确认通过' }).click()

  await expect(row).toContainText('已通过')
  await expect(row).toContainText('同意打码并隐去联系电话')

  await page.reload()
  const reloadedCard = page.locator('.el-card').filter({ hasText: '隐私处理申请' })
  await expect(reloadedCard.getByText('已通过', { exact: true }).first()).toBeVisible()
  await expect(reloadedCard.getByText('同意打码并隐去联系电话')).toBeVisible()

  const publicDetail = await request.get(
    `${GATEWAY_URL}/api/v1/public/consultations/${id}`,
    { headers: authHeaders(studentToken) },
  )
  expect(publicDetail.status()).toBe(200)
  const publicBody = (await publicDetail.json()) as { question: string; redacted: boolean }
  expect(publicBody.question).toBe(redactedContent)
  expect(publicBody.redacted).toBe(true)
  await adminPage.close()
})

test('单位经办人申请转受限，管理员通过后从公开大厅移除', async ({
  page,
  browser,
  request,
}) => {
  const suffix = Date.now().toString(36)
  const content = `E2E 转受限测试 ${suffix}：咨询内容涉及内部流程细节，申请转为受限可见。`
  const { id } = await createClosedConsultation(request, {
    content,
    reply: '已答复该咨询。',
  })

  await loginViaUnified(page, 'staff01', DEMO_PASSWORD, 'staff')
  await page.goto(`${UNIT_URL}/workbench/${id}`)
  const privacyCard = page.locator('.el-card').filter({ hasText: '隐私处理申请' })
  await expect(privacyCard).toBeVisible()
  await page.getByRole('button', { name: '申请隐私处理' }).first().click()

  const requestDialog = page.getByRole('dialog', { name: '申请隐私处理' })
  await requestDialog
    .locator('.el-radio')
    .filter({ hasText: '转为受限可见' })
    .click()
  await requestDialog.locator('textarea').fill('涉及内部流程细节建议改为受限可见')
  await requestDialog.getByRole('button', { name: '提交申请' }).click()
  await expect(privacyCard.getByText('待审批', { exact: true })).toBeVisible()
  await expect(privacyCard.getByText('转为受限可见', { exact: true })).toBeVisible()

  const adminPage = await browser.newPage()
  await loginViaUnified(adminPage, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await adminPage.goto(`${ADMIN_URL}/sensitive-findings?tab=privacy`)
  const row = adminPage
    .locator('#pane-privacy .el-table__row')
    .filter({ hasText: `咨询 #${id}` })
  await expect(row).toBeVisible()
  await row.getByRole('button', { name: '通过' }).click()

  const decisionDialog = adminPage.getByRole('dialog', { name: '通过：转为受限可见' })
  await expect(decisionDialog).toBeVisible()
  await expect(
    decisionDialog.getByRole('textbox', { name: /遮挡后的公开版本正文/ }),
  ).toHaveCount(0)
  await decisionDialog.getByRole('textbox', { name: /审批意见/ }).fill('同意改为受限可见')
  await decisionDialog.getByRole('button', { name: '确认通过' }).click()
  await expect(row).toContainText('已通过')

  const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
  const publicDetail = await request.get(
    `${GATEWAY_URL}/api/v1/public/consultations/${id}`,
    { headers: authHeaders(studentToken) },
  )
  expect(publicDetail.status()).toBe(404)
  await adminPage.close()
})

test('管理员可驳回待审批隐私申请并保留审批原因', async ({
  browser,
  request,
}) => {
  const suffix = Date.now().toString(36)
  const { id } = await createClosedConsultation(request, {
    content: `E2E 驳回测试 ${suffix}：该咨询正文无需打码，用于验证驳回流程。`,
    reply: '已答复该咨询。',
  })
  const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
  const createdRequest = await request.post(`${GATEWAY_URL}/api/v1/privacy-requests`, {
    headers: authHeaders(studentToken),
    data: {
      consultation_id: id,
      request_type: 'redact',
      reason: 'E2E 提交一个用于驳回的申请',
    },
  })
  expect(createdRequest.status(), await createdRequest.text()).toBe(201)

  const adminPage = await browser.newPage()
  await loginViaUnified(adminPage, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await adminPage.goto(`${ADMIN_URL}/sensitive-findings?tab=privacy`)
  const row = adminPage
    .locator('#pane-privacy .el-table__row')
    .filter({ hasText: `咨询 #${id}` })
  await expect(row).toBeVisible()
  await row.getByRole('button', { name: '驳回' }).click()

  const rejectDialog = adminPage.getByRole('dialog', { name: '驳回：申请打码' })
  await expect(rejectDialog).toBeVisible()
  await rejectDialog.getByRole('textbox', { name: /驳回原因/ }).fill('正文无需打码，不符合处理条件')
  await rejectDialog.getByRole('button', { name: '确认驳回' }).click()
  await expect(row).toContainText('已驳回')
  await expect(row).toContainText('正文无需打码，不符合处理条件')
  await adminPage.close()
})

test('申请人可撤回待审批隐私申请，管理员列表显示姓名与已撤回状态', async ({
  page,
  browser,
  request,
}) => {
  const suffix = Date.now().toString(36)
  const { id } = await createClosedConsultation(request, {
    content: `E2E 撤回测试 ${suffix}：该咨询用于验证申请人撤回待审批隐私申请。`,
    reply: '已答复该咨询。',
  })
  const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
  const me = await request.get(`${GATEWAY_URL}/api/v1/auth/me`, {
    headers: authHeaders(studentToken),
  })
  const requesterName = ((await me.json()) as { display_name: string }).display_name

  await loginViaUnified(page, 'student01', DEMO_PASSWORD, 'student')
  await page.goto(`${STUDENT_URL}/mine/${id}`)
  const privacyCard = page.locator('.el-card').filter({ hasText: '隐私处理申请' })
  await privacyCard.getByRole('button', { name: '申请隐私处理' }).click()
  const requestDialog = page.getByRole('dialog', { name: '申请隐私处理' })
  await requestDialog.locator('textarea').fill('提交后准备撤回的隐私申请')
  await requestDialog.getByRole('button', { name: '提交申请' }).click()
  await expect(privacyCard.getByText('待审批', { exact: true })).toBeVisible()
  await expect(privacyCard.getByRole('button', { name: '申请隐私处理' })).toBeDisabled()

  await privacyCard.getByRole('button', { name: '撤回申请' }).click()
  const confirmBox = page.locator('.el-message-box')
  await expect(confirmBox).toBeVisible()
  await expect(confirmBox).toContainText('确定撤回隐私处理申请')
  await confirmBox.locator('.el-button--primary').click()
  await expect(page.getByText('隐私处理申请已撤回')).toBeVisible()
  await expect(privacyCard.getByText('已撤回', { exact: true })).toBeVisible()
  await expect(privacyCard.getByRole('button', { name: '申请隐私处理' })).toBeEnabled()

  const adminPage = await browser.newPage()
  await loginViaUnified(adminPage, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await adminPage.goto(`${ADMIN_URL}/sensitive-findings?tab=privacy`)
  const row = adminPage
    .locator('#pane-privacy .el-table__row')
    .filter({ hasText: `咨询 #${id}` })
  await expect(row).toBeVisible()
  await expect(row).toContainText(requesterName)
  await expect(row).toContainText('已撤回')
  await adminPage.close()
})

test('管理员批准打码时同步更新公开阶段进展与最终答复', async ({
  browser,
  request,
}) => {
  const suffix = Date.now().toString(36)
  const phone = '13912345678'
  const content = `E2E 同步打码测试 ${suffix}：公开正文包含联系电话 ${phone}。`
  const progress = `阶段进展：已联系学生，联系电话 ${phone}。`
  const reply = `最终答复：已处理完成，联系电话 ${phone}。`
  const redactedContent = `E2E 同步打码测试 ${suffix}：公开正文（联系方式已隐去）。`
  const redactedProgress = '阶段进展：已联系学生并确认处理时间。'
  const redactedReply = '最终答复：已处理完成，联系方式已隐去。'
  const { id } = await createClosedConsultation(request, {
    content,
    progress,
    reply,
  })

  const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
  const me = await request.get(`${GATEWAY_URL}/api/v1/auth/me`, {
    headers: authHeaders(studentToken),
  })
  const requesterName = ((await me.json()) as { display_name: string }).display_name
  const createdRequest = await request.post(`${GATEWAY_URL}/api/v1/privacy-requests`, {
    headers: authHeaders(studentToken),
    data: {
      consultation_id: id,
      request_type: 'redact',
      reason: '公开正文、阶段进展与最终答复均包含联系电话',
    },
  })
  expect(createdRequest.status(), await createdRequest.text()).toBe(201)

  const adminPage = await browser.newPage()
  await loginViaUnified(adminPage, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await adminPage.goto(`${ADMIN_URL}/sensitive-findings?tab=privacy`)
  const row = adminPage
    .locator('#pane-privacy .el-table__row')
    .filter({ hasText: `咨询 #${id}` })
  await expect(row).toBeVisible()
  await expect(row).toContainText(requesterName)
  await row.getByRole('button', { name: '通过' }).click()

  const decisionDialog = adminPage.getByRole('dialog', { name: '通过：申请打码' })
  await expect(decisionDialog).toBeVisible()
  const contentBox = decisionDialog.getByRole('textbox', {
    name: /遮挡后的公开版本正文/,
  })
  await expect(contentBox).not.toHaveValue(content)
  await expect(contentBox).toHaveValue(new RegExp(`139\\*\\*\\*\\*5678`))
  const progressBox = decisionDialog.getByRole('textbox', {
    name: /遮挡后的公开阶段进展/,
  })
  await expect(progressBox).not.toHaveValue(progress)
  await expect(progressBox).toHaveValue(/139\*\*\*\*5678/)
  const replyBox = decisionDialog.getByRole('textbox', {
    name: /遮挡后的最终答复/,
  })
  await expect(replyBox).not.toHaveValue(reply)
  await expect(replyBox).toHaveValue(/139\*\*\*\*5678/)

  await contentBox.fill(redactedContent)
  await progressBox.fill(redactedProgress)
  await replyBox.fill(redactedReply)
  await decisionDialog.getByRole('textbox', { name: /审批意见/ }).fill('同意同步遮挡公开正文、进展和最终答复')
  await decisionDialog.getByRole('button', { name: '确认通过' }).click()
  await expect(row).toContainText('已通过')

  const publicDetail = await request.get(
    `${GATEWAY_URL}/api/v1/public/consultations/${id}`,
    { headers: authHeaders(studentToken) },
  )
  expect(publicDetail.status()).toBe(200)
  const publicBody = (await publicDetail.json()) as {
    question: string
    answer: string
    redacted: boolean
    events: Array<{ event_type: string; text: string }>
  }
  expect(publicBody.question).toBe(redactedContent)
  expect(publicBody.answer).toBe(redactedReply)
  expect(publicBody.redacted).toBe(true)
  expect(
    publicBody.events.some(
      (event) => event.event_type === 'progress' && event.text === redactedProgress,
    ),
  ).toBe(true)
  expect(JSON.stringify(publicBody)).not.toContain(phone)
  await adminPage.close()
})
