<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { http, toApiError } from '@/api/client'
import {
  assignAdminConsultation,
  directCloseAdminConsultation,
  directUpdateAdminConsultation,
  fetchAdminConsultation,
  reassignAdminConsultation,
  voidAdminConsultation,
} from '@/api/consultations'
import { listAllStaff } from '@/api/users'
import type { AdminUser } from '@/types/api'
import type {
  AdminConsultationDetail,
  ConsultationImage,
  ConsultationStatus,
} from '@/types/consultation'
import { REASON_MIN_LENGTH, formatDateTime, roleLabel } from '@/utils/prompt'

const route = useRoute()
const router = useRouter()
const consultationId = Number(route.params.id)

const TYPE_LABELS: Record<string, string> = {
  consultation: '事务咨询',
  suggestion: '意见建议',
  complaint: '投诉举报',
  repair: '报修建议',
}

const STATUS_LABELS: Record<ConsultationStatus, string> = {
  pending: '待受理',
  processing: '处理中',
  supervising: '督办中',
  closed: '已办结',
  cancelled: '已取消',
}

const EVENT_LABELS: Record<string, string> = {
  created: '提交咨询',
  edited: '编辑正文',
  claimed: '认领',
  assigned: '分派',
  reassigned: '改派',
  transferred: '转办',
  supplement_request: '退回补充',
  progress: '阶段进展',
  final_reply: '最终答复',
  reply_withdrawn: '撤销答复',
  closed: '关闭',
  resolved_confirmed: '确认已解决',
  cancelled: '取消',
  voided: '作废',
  evaluation: '首次评价',
  evaluation_follow_up: '追评',
  rectification: '整改',
  contact_record: '联系记录',
  supervision: '自动督办',
  privacy_decided: '隐私申请决定',
  faq_marking_decided: '常见问题审批',
  message: '学生追加',
}

const METHOD_LABELS: Record<string, string> = {
  phone: '电话',
  sms: '短信',
  email: '邮件',
  onsite: '现场',
  other: '其他',
}

const detail = ref<AdminConsultationDetail | null>(null)
const loading = ref(false)
const errorMessage = ref('')
const staff = ref<AdminUser[]>([])
const narrow = ref(false)
let narrowMedia: MediaQueryList | null = null

function onNarrowChange(event: MediaQueryListEvent): void {
  narrow.value = event.matches
}

const imagePreviews = ref<Record<number, string>>({})
const imagePreviewError = ref('')
const objectUrls: string[] = []

function clearImagePreviews(): void {
  for (const url of objectUrls) URL.revokeObjectURL(url)
  objectUrls.length = 0
  imagePreviews.value = {}
  imagePreviewError.value = ''
}

async function loadImagePreviews(images: ConsultationImage[]): Promise<void> {
  clearImagePreviews()
  for (const image of images) {
    if (!image.url) continue
    try {
      const response = await http.get<Blob>(image.url, { responseType: 'blob' })
      if (!(response.data instanceof Blob)) continue
      const objectUrl = URL.createObjectURL(response.data)
      objectUrls.push(objectUrl)
      imagePreviews.value = { ...imagePreviews.value, [image.image_id]: objectUrl }
    } catch {
      imagePreviewError.value = '部分图片预览加载失败，不影响原文与办理记录查看。'
    }
  }
}

onUnmounted(() => {
  clearImagePreviews()
  narrowMedia?.removeEventListener('change', onNarrowChange)
})

const activeStaffOptions = computed(() =>
  staff.value.filter((item) => item.is_active && item.unit_id !== null),
)

const isTerminal = computed(() =>
  detail.value?.status === 'closed' || detail.value?.status === 'cancelled',
)
const canAssign = computed(() => !!detail.value && !detail.value.claimed && !isTerminal.value)
const canReassign = computed(() => !!detail.value && detail.value.claimed && !isTerminal.value)
const canDirectUpdate = computed(
  () => detail.value?.status === 'pending' && detail.value.claimed === false,
)
const canDirectClose = computed(() => !!detail.value && !isTerminal.value)
const canVoid = computed(() => !!detail.value && detail.value.status !== 'cancelled')

const handlerName = computed(() => {
  const userId = detail.value?.claimed_by
  if (!userId) return '未认领'
  const user = staff.value.find((item) => item.user_id === userId)
  return user
    ? `${user.display_name}（#${userId}）｜${user.unit_name ?? '未归属单位'}`
    : `#${userId}`
})

const studentDisplay = computed(() => {
  const student = detail.value?.student
  if (!student) return '未向目标单位公开身份（管理员可见学生 ID）'
  const identity = [student.student_no, student.identity_category, student.unit_name]
    .filter((value) => value)
    .join('｜')
  return `${student.display_name ?? '—'}${identity ? `｜${identity}` : ''}`
})

const statusTag = computed(() => {
  const status = detail.value?.status
  if (status === 'pending') return 'warning'
  if (status === 'supervising') return 'danger'
  if (status === 'closed') return 'success'
  if (status === 'cancelled') return 'info'
  return 'primary'
})

function eventLabel(eventType: string): string {
  return EVENT_LABELS[eventType] ?? eventType
}

function apiErrorText(error: unknown): string {
  const apiError = toApiError(error)
  const fields = Object.values(apiError.fieldErrors)
  return fields.length ? `${apiError.message}：${fields.join('；')}` : apiError.message
}

async function loadStaff(): Promise<void> {
  try {
    staff.value = await listAllStaff()
  } catch (error) {
    ElMessage.warning(`经办人员列表加载失败：${toApiError(error).message}`)
  }
}

async function loadDetail(): Promise<void> {
  if (!Number.isInteger(consultationId) || consultationId <= 0) {
    errorMessage.value = '咨询编号不合法'
    return
  }
  loading.value = true
  errorMessage.value = ''
  clearImagePreviews()
  try {
    const result = await fetchAdminConsultation(consultationId)
    detail.value = result
    void loadImagePreviews(result.images)
  } catch (error) {
    detail.value = null
    const apiError = toApiError(error)
    errorMessage.value = apiError.status === 404 ? '咨询不存在或无权查看' : apiError.message
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  narrowMedia = window.matchMedia('(max-width: 768px)')
  narrow.value = narrowMedia.matches
  narrowMedia.addEventListener('change', onNarrowChange)
  await Promise.all([loadDetail(), loadStaff()])
})

// ---------------------------------------------------------------- 分派／改派

const assignForm = reactive({
  visible: false,
  mode: 'assign' as 'assign' | 'reassign',
  targetUserId: null as number | null,
  targetUnitId: null as number | null,
  reason: '',
  expectedVersion: 0,
  submitting: false,
  error: '',
})

const selectedTarget = computed(
  () => staff.value.find((item) => item.user_id === assignForm.targetUserId) ?? null,
)

const assignTitle = computed(() => (assignForm.mode === 'assign' ? '分派经办人' : '改派／跨单位转办'))

const assignValid = computed(
  () =>
    assignForm.targetUserId !== null &&
    assignForm.targetUnitId !== null &&
    assignForm.reason.trim().length >= REASON_MIN_LENGTH &&
    assignForm.reason.trim().length <= 200,
)

function openAssign(): void {
  const current = detail.value
  if (!current) return
  Object.assign(assignForm, {
    visible: true,
    mode: current.claimed ? 'reassign' : 'assign',
    targetUserId: null,
    targetUnitId: null,
    reason: '',
    expectedVersion: current.row_version,
    submitting: false,
    error: '',
  })
}

function targetChanged(userId: number | null): void {
  const target = activeStaffOptions.value.find((item) => item.user_id === userId)
  assignForm.targetUnitId = target?.unit_id ?? null
}

async function submitAssign(): Promise<void> {
  const current = detail.value
  if (!current || assignForm.targetUserId === null) return
  assignForm.submitting = true
  assignForm.error = ''
  try {
    const body = {
      target_user_id: assignForm.targetUserId,
      reason: assignForm.reason.trim(),
      expected_version: assignForm.expectedVersion,
    }
    if (assignForm.mode === 'assign') {
      await assignAdminConsultation(current.id, body)
      ElMessage.success('已分派经办人，目标单位随经办人归属更新')
    } else {
      await reassignAdminConsultation(current.id, body)
      ElMessage.success('已改派经办人；跨单位时目标单位同步变更并重新计时')
    }
    assignForm.visible = false
    await loadDetail()
  } catch (error) {
    const apiError = toApiError(error)
    assignForm.error = apiErrorText(error)
    if (apiError.status === 409) {
      await loadDetail()
      assignForm.error = `${apiErrorText(error)}（详情已刷新，请关闭后重新打开操作）`
    }
  } finally {
    assignForm.submitting = false
  }
}

// ---------------------------------------------------------------- 直接更新

const updateForm = reactive({
  visible: false,
  content: '',
  visibility: 'restricted' as 'public' | 'restricted',
  identityVisible: true,
  originalContent: '',
  originalVisibility: 'restricted' as 'public' | 'restricted',
  originalIdentityVisible: true,
  reason: '',
  expectedVersion: 0,
  submitting: false,
  error: '',
})

const updateContentTrimmed = computed(() => updateForm.content.trim())
const updateChanged = computed(
  () =>
    updateContentTrimmed.value !== updateForm.originalContent ||
    updateForm.visibility !== updateForm.originalVisibility ||
    updateForm.identityVisible !== updateForm.originalIdentityVisible,
)
const updateValid = computed(
  () =>
    updateChanged.value &&
    updateContentTrimmed.value.length >= 10 &&
    updateContentTrimmed.value.length <= 1000 &&
    updateForm.reason.trim().length >= REASON_MIN_LENGTH &&
    updateForm.reason.trim().length <= 200,
)

function openUpdate(): void {
  const current = detail.value
  if (!current) return
  Object.assign(updateForm, {
    visible: true,
    content: current.content,
    visibility: current.visibility,
    identityVisible: current.identity_visible_to_unit,
    originalContent: current.content,
    originalVisibility: current.visibility,
    originalIdentityVisible: current.identity_visible_to_unit,
    reason: '',
    expectedVersion: current.row_version,
    submitting: false,
    error: '',
  })
}

async function submitUpdate(): Promise<void> {
  const current = detail.value
  if (!current || !updateValid.value) return
  updateForm.submitting = true
  updateForm.error = ''
  try {
    const body: {
      content?: string
      visibility?: 'public' | 'restricted'
      identity_visible_to_unit?: boolean
      reason: string
      expected_version: number
    } = {
      reason: updateForm.reason.trim(),
      expected_version: updateForm.expectedVersion,
    }
    if (updateContentTrimmed.value !== updateForm.originalContent) {
      body.content = updateContentTrimmed.value
    }
    if (updateForm.visibility !== updateForm.originalVisibility) {
      body.visibility = updateForm.visibility
    }
    if (updateForm.identityVisible !== updateForm.originalIdentityVisible) {
      body.identity_visible_to_unit = updateForm.identityVisible
    }
    await directUpdateAdminConsultation(current.id, body)
    updateForm.visible = false
    ElMessage.success('咨询原文／公开设置已直接更新')
    await loadDetail()
  } catch (error) {
    const apiError = toApiError(error)
    updateForm.error = apiErrorText(error)
    if (apiError.status === 409) {
      await loadDetail()
      updateForm.error = `${apiErrorText(error)}（详情已刷新，请关闭后重新打开操作）`
    }
  } finally {
    updateForm.submitting = false
  }
}

// ---------------------------------------------------------------- 直接关闭

const closeForm = reactive({
  visible: false,
  reason: '',
  note: '',
  expectedVersion: 0,
  submitting: false,
  error: '',
})

const closeValid = computed(() => {
  const reasonLength = closeForm.reason.trim().length
  const noteLength = closeForm.note.trim().length
  return (
    reasonLength >= REASON_MIN_LENGTH &&
    reasonLength <= 200 &&
    (noteLength === 0 || (noteLength >= 2 && noteLength <= 500))
  )
})

function openClose(): void {
  const current = detail.value
  if (!current) return
  Object.assign(closeForm, {
    visible: true,
    reason: '',
    note: '',
    expectedVersion: current.row_version,
    submitting: false,
    error: '',
  })
}

async function submitClose(): Promise<void> {
  const current = detail.value
  if (!current || !closeValid.value) return
  closeForm.submitting = true
  closeForm.error = ''
  try {
    const note = closeForm.note.trim()
    await directCloseAdminConsultation(current.id, {
      reason: closeForm.reason.trim(),
      ...(note ? { note } : {}),
      expected_version: closeForm.expectedVersion,
    })
    closeForm.visible = false
    ElMessage.success('咨询已直接关闭')
    await loadDetail()
  } catch (error) {
    const apiError = toApiError(error)
    closeForm.error = apiErrorText(error)
    if (apiError.status === 409) {
      await loadDetail()
      closeForm.error = `${apiErrorText(error)}（详情已刷新，请关闭后重新打开操作）`
    }
  } finally {
    closeForm.submitting = false
  }
}

// ---------------------------------------------------------------- 作废

const voidForm = reactive({
  visible: false,
  reason: '',
  expectedVersion: 0,
  submitting: false,
  error: '',
})

const voidValid = computed(
  () =>
    voidForm.reason.trim().length >= REASON_MIN_LENGTH && voidForm.reason.trim().length <= 200,
)

function openVoid(): void {
  const current = detail.value
  if (!current) return
  Object.assign(voidForm, {
    visible: true,
    reason: '',
    expectedVersion: current.row_version,
    submitting: false,
    error: '',
  })
}

async function submitVoid(): Promise<void> {
  const current = detail.value
  if (!current || !voidValid.value) return
  voidForm.submitting = true
  voidForm.error = ''
  try {
    await voidAdminConsultation(current.id, {
      reason: voidForm.reason.trim(),
      expected_version: voidForm.expectedVersion,
    })
    voidForm.visible = false
    ElMessage.success('咨询已作废，原记录与历史保留')
    await loadDetail()
  } catch (error) {
    const apiError = toApiError(error)
    voidForm.error = apiErrorText(error)
    if (apiError.status === 409) {
      await loadDetail()
      voidForm.error = `${apiErrorText(error)}（详情已刷新，请关闭后重新打开操作）`
    }
  } finally {
    voidForm.submitting = false
  }
}
</script>

<template>
  <div v-loading="loading" class="consultation-detail">
    <div class="top-line">
      <el-button @click="router.push({ name: 'consultations' })">返回咨询列表</el-button>
      <el-button :loading="loading" @click="loadDetail">刷新详情</el-button>
    </div>

    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
      style="margin-bottom: 12px"
    />

    <div v-if="!detail && loading" class="loading-placeholder">正在加载咨询详情…</div>

    <template v-if="detail">
      <div class="page-card header-card">
        <div class="title-line">
          <div>
            <h2>咨询 #{{ detail.id }}｜{{ detail.topic_name }}</h2>
            <p class="muted">以下为管理员可见的内部原文与办理记录，请勿向学生或公开发布渠道直接复制受限内容。</p>
          </div>
          <el-tag :type="statusTag" size="large">{{ STATUS_LABELS[detail.status] ?? detail.status }}</el-tag>
        </div>

        <el-descriptions :column="narrow ? 1 : 3" border>
          <el-descriptions-item label="类型">{{ TYPE_LABELS[detail.type] ?? detail.type }}</el-descriptions-item>
          <el-descriptions-item label="主题">{{ detail.topic_name }}</el-descriptions-item>
          <el-descriptions-item label="目标单位">{{ detail.unit_name }}（#{{ detail.unit_id }}）</el-descriptions-item>
          <el-descriptions-item label="当前经办人">{{ handlerName }}</el-descriptions-item>
          <el-descriptions-item label="公开范围">{{ detail.visibility === 'public' ? '公开' : '仅本人和目标单位可见' }}</el-descriptions-item>
          <el-descriptions-item label="版本号">{{ detail.row_version }}</el-descriptions-item>
          <el-descriptions-item label="提交时间">{{ formatDateTime(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="认领时间">{{ formatDateTime(detail.claimed_at) }}</el-descriptions-item>
          <el-descriptions-item label="阶段截止日">{{ detail.stage_due_at ?? '—' }}</el-descriptions-item>
          <el-descriptions-item label="最近更新">{{ formatDateTime(detail.updated_at) }}</el-descriptions-item>
          <el-descriptions-item label="办结时间">{{ formatDateTime(detail.closed_at) }}</el-descriptions-item>
          <el-descriptions-item label="取消时间">{{ formatDateTime(detail.cancelled_at) }}</el-descriptions-item>
          <el-descriptions-item label="学生（受限信息）">
            {{ studentDisplay }}（学生 ID：{{ detail.student_id }}）
          </el-descriptions-item>
          <el-descriptions-item label="带入电话">{{ detail.phone ?? '未带入电话' }}</el-descriptions-item>
          <el-descriptions-item label="学生授权">身份{{ detail.identity_visible_to_unit ? '对目标单位可见' : '对目标单位匿名' }}；电话{{ detail.phone_included ? '已选择带入' : '未选择带入' }}</el-descriptions-item>
        </el-descriptions>
      </div>

      <div class="page-card section-card">
        <div class="section-heading">
          <h3>管理员处置</h3>
          <span v-if="detail.status === 'closed' || detail.status === 'cancelled'" class="muted">当前状态仅可查看记录；已取消的咨询不可重复作废。</span>
        </div>
        <div class="action-row">
          <el-button v-if="canAssign" type="primary" @click="openAssign">分派经办人</el-button>
          <el-button v-if="canReassign" type="primary" @click="openAssign">改派／跨单位转办</el-button>
          <el-button v-if="canDirectUpdate" @click="openUpdate">直接更新原文与公开设置</el-button>
          <el-button v-if="canDirectClose" type="warning" @click="openClose">直接关闭</el-button>
          <el-button v-if="canVoid" type="danger" plain @click="openVoid">作废</el-button>
          <span v-if="!canAssign && !canReassign && !canDirectUpdate && !canDirectClose && !canVoid" class="muted">当前没有可执行的管理员动作。</span>
        </div>
        <p class="muted action-hint">分派仅用于尚未认领的未结束咨询；改派可跨单位并会重新计时；直接更新原文仅用于待受理且未认领的咨询；所有动作必须填写原因并记入时间线。</p>
      </div>

      <div class="page-card section-card">
        <h3>原始正文（内部原文）</h3>
        <div class="original-content">{{ detail.content }}</div>
        <div v-if="detail.images.length" class="images">
          <div class="muted">附件图片（{{ detail.images.length }} 张）：</div>
          <div class="image-list">
            <template v-for="image in detail.images" :key="image.image_id">
              <el-image
                v-if="imagePreviews[image.image_id]"
                :src="imagePreviews[image.image_id]"
                :preview-src-list="Object.values(imagePreviews)"
                :initial-index="Object.keys(imagePreviews).indexOf(String(image.image_id))"
                fit="cover"
                class="image-item"
                :alt="`咨询 ${detail.id} 的图片 ${image.image_id}`"
              />
              <div v-else class="image-fallback">
                <span>图片 #{{ image.image_id }}</span>
                <span class="muted">{{ image.mime }}｜{{ Math.ceil(image.size_bytes / 1024) }} KB</span>
              </div>
            </template>
          </div>
          <p v-if="imagePreviewError" class="muted">{{ imagePreviewError }}</p>
        </div>
      </div>

      <div v-if="detail.public_content !== detail.content || detail.final_reply" class="page-card section-card">
        <h3>公开版本与正式答复</h3>
        <template v-if="detail.public_content !== detail.content">
          <div class="sub-label">对外公开版正文</div>
          <div class="original-content">{{ detail.public_content }}</div>
        </template>
        <template v-if="detail.final_reply">
          <div class="sub-label">最终答复</div>
          <div class="original-content">{{ detail.final_reply }}</div>
        </template>
      </div>

      <div class="page-card section-card">
        <h3>办理时间线（{{ detail.events.length }} 条）</h3>
        <p v-if="!detail.events.length" class="muted">暂无办理记录。</p>
        <el-timeline v-else>
          <el-timeline-item v-for="event in detail.events" :key="event.id" :timestamp="formatDateTime(event.created_at)" placement="top">
            <div class="event-title">
              {{ eventLabel(event.event_type) }}
              <el-tag size="small" :type="event.visibility === 'public' ? 'success' : 'info'">
                {{ event.visibility === 'public' ? '公开记录' : '内部记录' }}
              </el-tag>
            </div>
            <div v-if="event.body" class="event-body">{{ event.body }}</div>
            <div v-if="event.public_body && event.public_body !== event.body" class="event-public">公开版本：{{ event.public_body }}</div>
            <div v-if="event.reason" class="muted">原因：{{ event.reason }}</div>
            <div class="muted">
              操作者：{{ event.actor_role ? roleLabel(event.actor_role) : '系统' }}{{ event.actor_id ? `（#${event.actor_id}）` : '' }}
            </div>
          </el-timeline-item>
        </el-timeline>
      </div>

      <div v-if="detail.evaluations.length || detail.rectifications.length || detail.contact_records.length" class="page-card section-card">
        <h3>评价、整改与联系记录</h3>
        <template v-if="detail.evaluations.length">
          <div class="sub-label">评价记录</div>
          <ul class="record-list">
            <li v-for="evaluation in detail.evaluations" :key="evaluation.id">
              {{ evaluation.kind === 'follow_up' ? '追评' : '首次评价' }}｜{{ evaluation.rating }} 星｜{{ evaluation.is_public ? '评价者同意公开' : '不公开' }}｜{{ formatDateTime(evaluation.created_at) }}
              <div v-if="evaluation.comment" class="record-text">{{ evaluation.comment }}</div>
            </li>
          </ul>
        </template>
        <template v-if="detail.rectifications.length">
          <div class="sub-label">整改记录</div>
          <ul class="record-list">
            <li v-for="item in detail.rectifications" :key="item.id">
              第 {{ item.round }} 轮｜{{ item.initiator === 'student' ? '学生反馈未解决' : '单位主动整改' }}｜{{ formatDateTime(item.created_at) }}
              <div class="record-text">说明：{{ item.description }}</div>
              <div v-if="item.resolution" class="record-text">处理结果：{{ item.resolution }}</div>
              <div class="muted">{{ item.resolved_at ? `关闭时间：${formatDateTime(item.resolved_at)}` : '尚未关闭' }}</div>
            </li>
          </ul>
        </template>
        <template v-if="detail.contact_records.length">
          <div class="sub-label">联系记录</div>
          <ul class="record-list">
            <li v-for="record in detail.contact_records" :key="record.id">
              {{ METHOD_LABELS[record.method] ?? record.method }}｜{{ record.is_public ? '公开结果' : '仅内部可见' }}｜{{ formatDateTime(record.created_at) }}
              <div class="record-text">{{ record.result }}</div>
            </li>
          </ul>
        </template>
      </div>
    </template>

    <el-dialog v-model="assignForm.visible" :title="assignTitle" width="620px">
      <el-alert v-if="assignForm.error" :title="assignForm.error" type="error" :closable="false" style="margin-bottom: 12px" />
      <el-alert
        title="经办人列表只包含启用且已归属单位的账号。管理员可选择任意单位人员；改派到其他单位会同时变更目标单位并重新开始阶段计时。"
        type="info"
        :closable="false"
        style="margin-bottom: 12px"
      />
      <el-form label-width="110px">
        <el-form-item label="目标经办人" required>
          <el-select
            v-model="assignForm.targetUserId"
            filterable
            placeholder="按姓名或单位搜索经办人员"
            style="width: 100%"
            no-data-text="暂无启用且已归属单位的经办人员"
            @change="targetChanged"
          >
            <el-option
              v-for="person in activeStaffOptions"
              :key="person.user_id"
              :label="`${person.display_name}（#${person.user_id}）｜${person.unit_name ?? '未命名单位'}`"
              :value="person.user_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item v-if="selectedTarget" label="单位变化">
          <span>
            {{ detail?.unit_name }} → {{ selectedTarget.unit_name ?? '未命名单位' }}
            <el-tag v-if="selectedTarget.unit_id !== detail?.unit_id" type="warning" size="small">跨单位</el-tag>
          </span>
        </el-form-item>
        <el-form-item label="原因" required>
          <el-input
            v-model="assignForm.reason"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="至少 4 个字，如：按职责分派给后勤维修经办人"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="assignForm.visible = false">取消</el-button>
        <el-button type="primary" :loading="assignForm.submitting" :disabled="!assignValid" @click="submitAssign">
          {{ assignForm.mode === 'assign' ? '确认分派' : '确认改派' }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="updateForm.visible" title="直接更新原文与公开设置" width="720px">
      <el-alert v-if="updateForm.error" :title="updateForm.error" type="error" :closable="false" style="margin-bottom: 12px" />
      <el-alert
        title="仅待受理且未认领的咨询可直接更新。未打码的咨询修改正文时，公开版本会同步为新的正文；已打码的咨询公开版本不会被覆盖。"
        type="warning"
        :closable="false"
        style="margin-bottom: 12px"
      />
      <el-form label-position="top">
        <el-form-item label="原始正文（10—1000 字）" required>
          <el-input
            v-model="updateForm.content"
            type="textarea"
            :rows="7"
            maxlength="1000"
            show-word-limit
            placeholder="请输入完整咨询正文"
          />
        </el-form-item>
        <el-form-item label="公开范围">
          <el-radio-group v-model="updateForm.visibility">
            <el-radio value="restricted">仅本人和目标单位可见</el-radio>
            <el-radio value="public">公开</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="对目标单位的身份可见性">
          <el-switch v-model="updateForm.identityVisible" active-text="显示身份" inactive-text="匿名提交" />
        </el-form-item>
        <el-form-item label="更新原因" required>
          <el-input
            v-model="updateForm.reason"
            type="textarea"
            :rows="2"
            maxlength="200"
            show-word-limit
            placeholder="至少 4 个字，会记入时间线与审计"
          />
        </el-form-item>
      </el-form>
      <p class="muted">请至少修改一项内容后再提交；提交时携带当前版本号 {{ updateForm.expectedVersion }}。</p>
      <template #footer>
        <el-button @click="updateForm.visible = false">取消</el-button>
        <el-button type="primary" :loading="updateForm.submitting" :disabled="!updateValid" @click="submitUpdate">确认更新</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="closeForm.visible" title="直接关闭咨询" width="640px">
      <el-alert v-if="closeForm.error" :title="closeForm.error" type="error" :closable="false" style="margin-bottom: 12px" />
      <el-alert
        title="直接关闭会使该咨询进入已办结，不代替经办人填写最终答复；学生端会看到已办结。请填写原因，必要时在说明中写明处理依据。"
        type="warning"
        :closable="false"
        style="margin-bottom: 12px"
      />
      <el-form label-width="100px">
        <el-form-item label="关闭原因" required>
          <el-input
            v-model="closeForm.reason"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="至少 4 个字"
          />
        </el-form-item>
        <el-form-item label="处理说明">
          <el-input
            v-model="closeForm.note"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            placeholder="选填，2—500 字；会记入咨询时间线"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="closeForm.visible = false">取消</el-button>
        <el-button type="warning" :loading="closeForm.submitting" :disabled="!closeValid" @click="submitClose">确认直接关闭</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="voidForm.visible" title="作废咨询" width="600px">
      <el-alert v-if="voidForm.error" :title="voidForm.error" type="error" :closable="false" style="margin-bottom: 12px" />
      <el-alert
        title="作废会把咨询主状态置为已取消并从公开大厅移除；原文、答复与历史记录保留，供管理员追溯。通常仅用于重复、无效或误提交的咨询。"
        type="error"
        :closable="false"
        style="margin-bottom: 12px"
      />
      <el-form label-position="top">
        <el-form-item label="作废原因" required>
          <el-input
            v-model="voidForm.reason"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="至少 4 个字，如：重复提交，保留首条处理"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="voidForm.visible = false">取消</el-button>
        <el-button type="danger" :loading="voidForm.submitting" :disabled="!voidValid" @click="submitVoid">确认作废</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.consultation-detail {
  max-width: 1320px;
  margin: 0 auto;
}

.top-line {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.loading-placeholder {
  padding: 48px 20px;
  text-align: center;
  color: #909399;
}

.header-card,
.section-card {
  margin-bottom: 12px;
}

.title-line {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
}

.title-line h2 {
  margin: 0 0 4px;
}

.title-line p {
  margin: 0;
}

.section-card h3 {
  margin: 0 0 12px;
}

.section-heading {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin-bottom: 12px;
}

.section-heading h3 {
  margin: 0;
}

.action-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.action-hint {
  margin: 10px 0 0;
  line-height: 1.7;
}

.original-content {
  white-space: pre-wrap;
  line-height: 1.8;
  padding: 12px;
  border-radius: 4px;
  background: #fafafa;
  border: 1px solid #ebeef5;
}

.sub-label {
  margin: 12px 0 6px;
  font-size: 13px;
  font-weight: 600;
}

.images {
  margin-top: 12px;
}

.image-list {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 8px;
}

.image-item {
  width: 120px;
  height: 120px;
  border-radius: 4px;
  border: 1px solid #ebeef5;
}

.image-fallback {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  width: 120px;
  height: 120px;
  padding: 8px;
  box-sizing: border-box;
  font-size: 12px;
  border-radius: 4px;
  background: #f5f7fa;
  border: 1px solid #ebeef5;
}

.event-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-weight: 600;
}

.event-body {
  white-space: pre-wrap;
  margin: 6px 0 2px;
  line-height: 1.7;
}

.event-public {
  margin-top: 4px;
  padding: 6px 8px;
  border-left: 3px solid #e6a23c;
  background: #fdf6ec;
  white-space: pre-wrap;
}

.record-list {
  margin: 0 0 8px;
  padding-left: 20px;
  line-height: 1.9;
}

.record-text {
  white-space: pre-wrap;
  line-height: 1.7;
}

@media (max-width: 768px) {
  .top-line,
  .title-line,
  .section-heading,
  .action-row {
    flex-wrap: wrap;
  }

  .title-line h2 {
    font-size: 20px;
    overflow-wrap: anywhere;
  }

  .original-content,
  .event-body,
  .event-public,
  .record-text {
    overflow-wrap: anywhere;
  }

  .record-list {
    padding-left: 18px;
  }
}
</style>
