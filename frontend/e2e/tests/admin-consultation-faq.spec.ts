import { randomUUID } from 'node:crypto'

import { expect, test } from '@playwright/test'

import {
  ADMIN_PASSWORD,
  ADMIN_URL,
  ADMIN_USERNAME,
  DEMO_PASSWORD,
  GATEWAY_URL,
  apiLogin,
  authHeaders,
  catalogId,
  createClosedConsultation,
  getCatalog,
  loginViaUnified,
  selectOption,
  uniqueKey,
} from './helpers'

interface StaffOption {
  user_id: number
  display_name: string
  unit_name: string | null
}

async function createPendingConsultation(
  request: any,
  studentToken: string,
  topicId: number,
  unitId: number,
  content: string,
): Promise<number> {
  const response = await request.post(`${GATEWAY_URL}/api/v1/consultations`, {
    headers: { ...authHeaders(studentToken), 'Idempotency-Key': uniqueKey() },
    data: {
      type: 'consultation',
      topic_id: topicId,
      unit_id: unitId,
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

test('管理员可筛选并处置未认领咨询（直接更新、分派、改派、关闭、作废）', async ({
  page,
  request,
}) => {
  const catalog = await getCatalog(request)
  const adminToken = catalog.adminToken
  const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
  const suffix = randomUUID().slice(0, 8)
  const topicId = catalogId(catalog.topics, 'jwsw')
  const unitId = catalogId(catalog.units, 'jwc')
  const initialContent = `E2E 管理处置 ${suffix}：教学楼三楼走廊照明设备夜间持续闪烁，请尽快安排检修。`
  const updatedContent = `E2E 管理处置已更新 ${suffix}：教学楼三楼东侧走廊照明设备夜间闪烁，请后勤安排电工全面排查线路并更换灯管。`
  const consultationId = await createPendingConsultation(
    request,
    studentToken,
    topicId,
    unitId,
    initialContent,
  )
  const closeTargetId = await createPendingConsultation(
    request,
    studentToken,
    topicId,
    unitId,
    `E2E 管理员直接关闭 ${suffix}：该咨询用于验证管理员直接关闭未认领咨询流程。`,
  )

  const staffResponse = await request.get(
    `${GATEWAY_URL}/api/v1/admin/users?role=staff&page_size=100`,
    { headers: authHeaders(adminToken) },
  )
  expect(staffResponse.ok()).toBeTruthy()
  const staff = ((await staffResponse.json()).items as StaffOption[]).filter(
    (person) => person.unit_name !== null,
  )
  const staffOne = staff.find((person) => person.display_name === '经办人员一号')
  const staffTwo = staff.find((person) => person.display_name === '经办人员二号')
  expect(staffOne, '缺少种子经办人员一号').toBeTruthy()
  expect(staffTwo, '缺少种子经办人员二号').toBeTruthy()
  if (!staffOne || !staffTwo) return

  const staffOption = (person: StaffOption) =>
    `${person.display_name}（#${person.user_id}）｜${person.unit_name ?? '未命名单位'}`

  await loginViaUnified(page, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await page.goto(`${ADMIN_URL}/consultations`)
  await expect(page.getByRole('heading', { name: '咨询处置' })).toBeVisible()

  await selectOption(page, page.locator('.toolbar .el-select').nth(0), '待受理')
  await page
    .locator('.toolbar .el-checkbox')
    .filter({ hasText: '只看未认领' })
    .click()
  await page.getByRole('button', { name: '查询' }).click()
  await page.getByRole('link', { name: `#${consultationId}`, exact: true }).first().click()
  await expect(page).toHaveURL(`${ADMIN_URL}/consultations/${consultationId}`)
  await expect(
    page.getByRole('heading', { name: new RegExp(`咨询 #${consultationId}`) }),
  ).toBeVisible()
  await expect(page.locator('.title-line .el-tag')).toContainText('待受理')

  // 直接更新未认领咨询原文。
  await page.getByRole('button', { name: '直接更新原文与公开设置' }).click()
  const updateDialog = page.getByRole('dialog', { name: '直接更新原文与公开设置' })
  await expect(updateDialog).toBeVisible()
  await updateDialog.getByRole('textbox', { name: /原始正文/ }).fill(updatedContent)
  await updateDialog.getByRole('textbox', { name: /更新原因/ }).fill('E2E 直接更新咨询原文')
  await updateDialog.getByRole('button', { name: '确认更新' }).click()
  await expect(page.getByText('咨询原文／公开设置已直接更新')).toBeVisible()
  await expect(page.getByText(updatedContent).first()).toBeVisible()

  // 分派给本单位经办人。
  await page.getByRole('button', { name: '分派经办人' }).click()
  const assignDialog = page.getByRole('dialog', { name: '分派经办人' })
  await expect(assignDialog).toBeVisible()
  await selectOption(page, assignDialog.locator('.el-select'), staffOption(staffOne))
  await assignDialog.getByRole('textbox', { name: /原因/ }).fill('E2E 分派给本单位经办人员')
  await assignDialog.getByRole('button', { name: '确认分派' }).click()
  await expect(page.getByText('已分派经办人，目标单位随经办人归属更新')).toBeVisible()
  await expect(page.locator('.title-line .el-tag')).toContainText('处理中')
  await expect(page.locator('.el-descriptions').getByText(staffOne.display_name).first()).toBeVisible()

  // 跨单位改派给另一位经办人。
  await page.getByRole('button', { name: '改派／跨单位转办' }).click()
  const reassignDialog = page.getByRole('dialog', { name: '改派／跨单位转办' })
  await expect(reassignDialog).toBeVisible()
  await selectOption(page, reassignDialog.locator('.el-select'), staffOption(staffTwo))
  await expect(reassignDialog).toContainText('跨单位')
  await reassignDialog.getByRole('textbox', { name: /原因/ }).fill('E2E 跨单位改派给二号经办人')
  await reassignDialog.getByRole('button', { name: '确认改派' }).click()
  await expect(page.getByText('已改派经办人；跨单位时目标单位同步变更并重新计时')).toBeVisible()
  await expect(page.locator('.el-descriptions').getByText(staffTwo.display_name).first()).toBeVisible()
  await expect(
    page.locator('.el-descriptions').getByText(staffTwo.unit_name ?? '未命名单位').first(),
  ).toBeVisible()

  // 作废咨询。
  await page.getByRole('button', { name: '作废', exact: true }).click()
  const voidDialog = page.getByRole('dialog', { name: '作废咨询' })
  await expect(voidDialog).toBeVisible()
  await voidDialog.getByRole('textbox', { name: /作废原因/ }).fill('E2E 重复咨询作废处理')
  await voidDialog.getByRole('button', { name: '确认作废' }).click()
  await expect(page.getByText('咨询已作废，原记录与历史保留')).toBeVisible()
  await expect(page.locator('.title-line .el-tag')).toContainText('已取消')

  const voidedDetail = await request.get(
    `${GATEWAY_URL}/api/v1/admin/consultations/${consultationId}`,
    { headers: authHeaders(adminToken) },
  )
  expect(voidedDetail.status()).toBe(200)
  const voidedBody = (await voidedDetail.json()) as { status: string; content: string }
  expect(voidedBody.status).toBe('cancelled')
  expect(voidedBody.content).toBe(updatedContent)

  // 直接关闭另一条未认领咨询。
  await page.goto(`${ADMIN_URL}/consultations/${closeTargetId}`)
  await page.getByRole('button', { name: '直接关闭' }).click()
  const closeDialog = page.getByRole('dialog', { name: '直接关闭咨询' })
  await expect(closeDialog).toBeVisible()
  await closeDialog.getByRole('textbox', { name: /关闭原因/ }).fill('E2E 管理员直接关闭未认领咨询')
  await closeDialog.getByRole('textbox', { name: /处理说明/ }).fill('该事项已通过线下渠道核实并处理完成。')
  await closeDialog.getByRole('button', { name: '确认直接关闭' }).click()
  await expect(page.getByText('咨询已直接关闭')).toBeVisible()
  await expect(page.locator('.title-line .el-tag')).toContainText('已办结')

  const closedDetail = await request.get(
    `${GATEWAY_URL}/api/v1/admin/consultations/${closeTargetId}`,
    { headers: authHeaders(adminToken) },
  )
  expect(closedDetail.status()).toBe(200)
  expect(((await closedDetail.json()) as { status: string }).status).toBe('closed')
})

test('管理员可审批常见问题申请（同意与拒绝）', async ({ page, request }) => {
  const suffix = randomUUID().slice(0, 8)
  const studentToken = await apiLogin(request, 'student01', DEMO_PASSWORD)
  const staffToken = await apiLogin(request, 'staff01', DEMO_PASSWORD)
  const approveTarget = await createClosedConsultation(request, {
    content: `E2E FAQ 同意 ${suffix}：宿舍空调报修流程具有共性，可复用为常见问题。`,
    reply: '已安排维修并完成检修，处理流程已核实。',
  })
  const rejectTarget = await createClosedConsultation(request, {
    content: `E2E FAQ 拒绝 ${suffix}：该咨询为个案特殊情况，不适合作为常见问题。`,
    reply: '已按个案情况单独处理完成。',
  })

  const nominate = async (consultationId: number, reason: string) => {
    const response = await request.post(`${GATEWAY_URL}/api/v1/faq/nominations`, {
      headers: { ...authHeaders(staffToken), 'Idempotency-Key': uniqueKey() },
      data: { consultation_id: consultationId, reason },
    })
    expect(response.status(), await response.text()).toBe(201)
    return ((await response.json()) as { id: number }).id
  }
  await nominate(approveTarget.id, `E2E 申请将咨询 #${approveTarget.id} 标记为常见问题`)
  await nominate(rejectTarget.id, `E2E 申请将咨询 #${rejectTarget.id} 标记为常见问题`)

  const approveReason = '内容具有共性，公开答复完整，可复用为常见问题'
  const rejectReason = '个案特征明显，不列为常见问题'

  await loginViaUnified(page, ADMIN_USERNAME, ADMIN_PASSWORD, 'admin')
  await page.goto(`${ADMIN_URL}/faq-approvals`)
  await expect(page.getByRole('heading', { name: '常见问题审批' })).toBeVisible()

  const pendingRow = (consultationId: number) =>
    page.locator('.el-table__row').filter({ hasText: `咨询 #${consultationId}` })

  const approveRow = pendingRow(approveTarget.id)
  await expect(approveRow).toBeVisible()
  await approveRow.getByRole('button', { name: '同意', exact: true }).click()
  const approveDialog = page.getByRole('dialog', { name: '同意标记为常见问题' })
  await expect(approveDialog).toBeVisible()
  await approveDialog.getByRole('textbox', { name: /同意理由/ }).fill(approveReason)
  await approveDialog.getByRole('button', { name: '确认同意' }).click()
  await expect(page.getByText('已同意，该咨询将出现在公开大厅常见问题列表')).toBeVisible()
  await expect(approveRow).toHaveCount(0)

  await page.locator('.el-radio-button').filter({ hasText: '已同意' }).click()
  const approvedRow = pendingRow(approveTarget.id)
  await expect(approvedRow).toBeVisible()
  await expect(approvedRow).toContainText('已同意')
  await expect(approvedRow).toContainText(approveReason)

  await page.locator('.el-radio-button').filter({ hasText: '待审批' }).click()
  const rejectRow = pendingRow(rejectTarget.id)
  await expect(rejectRow).toBeVisible()
  await rejectRow.getByRole('button', { name: '拒绝', exact: true }).click()
  const rejectDialog = page.getByRole('dialog', { name: '拒绝常见问题申请' })
  await expect(rejectDialog).toBeVisible()
  await rejectDialog.getByRole('textbox', { name: /拒绝理由/ }).fill(rejectReason)
  await rejectDialog.getByRole('button', { name: '确认拒绝' }).click()
  await expect(page.getByText('已拒绝该常见问题申请')).toBeVisible()

  await page.locator('.el-radio-button').filter({ hasText: '已拒绝' }).click()
  const rejectedRow = pendingRow(rejectTarget.id)
  await expect(rejectedRow).toBeVisible()
  await expect(rejectedRow).toContainText('已拒绝')
  await expect(rejectedRow).toContainText(rejectReason)

  const faq = await request.get(`${GATEWAY_URL}/api/v1/faq?page_size=100`, {
    headers: authHeaders(studentToken),
  })
  expect(faq.status()).toBe(200)
  const faqItems = ((await faq.json()) as { items: Array<{ id: number; faq: boolean }> }).items
  expect(faqItems.some((item) => item.id === approveTarget.id && item.faq)).toBe(true)
  expect(faqItems.some((item) => item.id === rejectTarget.id && item.faq)).toBe(false)
})
