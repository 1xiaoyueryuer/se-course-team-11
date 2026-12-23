/** 交互小工具：原因输入（后端要求至少 4 个字符）与时间／角色显示。 */

import { ElMessageBox } from 'element-plus'

export const REASON_MIN_LENGTH = 4

/** 弹出「填写原因」对话框；用户取消返回 null，长度不足会就地提示。 */
export async function promptReason(title: string, message: string): Promise<string | null> {
  try {
    const result = await ElMessageBox.prompt(message, title, {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      inputPlaceholder: `至少 ${REASON_MIN_LENGTH} 个字，例如：${title}（管理员）`,
      inputValidator: (value: string) =>
        value && value.trim().length >= REASON_MIN_LENGTH
          ? true
          : `原因至少 ${REASON_MIN_LENGTH} 个字`,
    })
    return result.value.trim()
  } catch {
    return null
  }
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) {
    return '—'
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  const pad = (input: number): string => String(input).padStart(2, '0')
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ` +
    `${pad(date.getHours())}:${pad(date.getMinutes())}`
  )
}

export const ROLE_LABELS: Record<string, string> = {
  student: '学生',
  staff: '经办人员',
  admin: '学校管理员',
}

export const UNIT_KIND_LABELS: Record<string, string> = {
  department: '部门',
  college: '学院',
}

export function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role
}

export function unitKindLabel(kind: string): string {
  return UNIT_KIND_LABELS[kind] ?? kind
}
