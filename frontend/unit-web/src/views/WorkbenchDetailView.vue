<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import { newIdempotencyKey, toApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import SecureImage from '@/components/SecureImage.vue'
import {
  addContactRecord, addRectification, claimConsultation, closeConsultation,
  fetchUnitConsultation, finalReply, nominateFaq, publishProgress, readPhone, supplementRequest,
  transferConsultation, withdrawReply,
} from '@/api/consultation'
import {
  createPrivacyRequest,
  listPrivacyRequests,
  withdrawPrivacyRequest,
} from '@/api/privacy'
import type { PrivacyRequest, PrivacyRequestType, UnitConsultationDetail } from '@/types/api'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const id = Number(route.params.id)

const detail = ref<UnitConsultationDetail | null>(null)
const loading = ref(false)
const actionError = ref('')
const claimSaving = ref(false)

const progressVisible = ref(false)
const progressBody = ref('')
const progressPublicBody = ref('')
const progressSaving = ref(false)

const replyVisible = ref(false)
const replyBody = ref('')
const replyPublicBody = ref('')
const replySaving = ref(false)

const rectificationVisible = ref(false)
const rectificationDescription = ref('')
const rectificationSaving = ref(false)

const transferVisible = ref(false)
const transferTargetId = ref<number | null>(null)
const transferReason = ref('')
const transferSaving = ref(false)

const supplementVisible = ref(false)
const supplementReason = ref('')
const supplementSaving = ref(false)

const contactVisible = ref(false)
const contactMethod = ref('phone')
const contactResult = ref('')
const contactPublic = ref(true)
const contactSaving = ref(false)

const faqVisible = ref(false)
const faqReason = ref('')
const faqSaving = ref(false)

const privacyRequests = ref<PrivacyRequest[]>([])
const privacyVisible = ref(false)
const privacyType = ref<PrivacyRequestType>('redact')
const privacyReason = ref('')
const privacySaving = ref(false)

const phoneNum = ref<string | null>(null)
const phoneLoading = ref(false)
const narrow = ref(false)
let narrowMedia: MediaQueryList | null = null

function onNarrowChange(event: MediaQueryListEvent): void {
  narrow.value = event.matches
}

const canClaim = computed(() => detail.value?.status === 'pending' && !detail.value?.claimed)
const canAct = computed(() => detail.value?.status === 'processing' || detail.value?.status === 'supervising')
const canRectify = computed(() => (
  detail.value?.status === 'closed' && detail.value.claimed_by === auth.user?.user_id
))
const canRequestPrivacy = computed(
  () => !!detail.value && detail.value.status === 'closed' && detail.value.visibility === 'public',
)
const hasPendingPrivacy = computed(() =>
  privacyRequests.value.some((request) => request.status === 'pending'),
)

const PRIVACY_TYPE_LABELS: Record<string, string> = {
  redact: '申请打码',
  visibility_change: '转为受限可见',
}
const PRIVACY_STATUS_LABELS: Record<string, string> = {
  pending: '待审批',
  approved: '已通过',
  rejected: '已驳回',
  withdrawn: '已撤回',
}

const STATUS_LABELS: Record<string, string> = {
  pending: '待受理', processing: '办理中', supervising: '督办中', closed: '已办结', cancelled: '已取消',
}
const METHODS: Record<string, string> = {
  phone: '电话', sms: '短信', email: '邮件', onsite: '现场', other: '其他',
}

onMounted(async () => {
  narrowMedia = window.matchMedia('(max-width: 640px)')
  narrow.value = narrowMedia.matches
  narrowMedia.addEventListener('change', onNarrowChange)
  await loadDetail()
})

onUnmounted(() => {
  narrowMedia?.removeEventListener('change', onNarrowChange)
})

async function loadDetail(): Promise<void> {
  loading.value = true; actionError.value = ''
  try {
    detail.value = await fetchUnitConsultation(id)
    await loadPrivacyRequests()
  } catch (error) { ElMessage.error(toApiError(error).message) }
  finally { loading.value = false }
}

async function loadPrivacyRequests(): Promise<void> {
  try {
    const page = await listPrivacyRequests({
      consultation_id: id,
      page: 1,
      page_size: 100,
    })
    privacyRequests.value = page.items
  } catch (error) { ElMessage.error(toApiError(error).message) }
}

function privacyStatusTag(status: string): 'warning' | 'success' | 'danger' | 'info' {
  if (status === 'pending') return 'warning'
  if (status === 'approved') return 'success'
  if (status === 'rejected') return 'danger'
  return 'info'
}

function openPrivacyDialog(): void {
  if (!canRequestPrivacy.value || hasPendingPrivacy.value) return
  privacyType.value = 'redact'
  privacyReason.value = ''
  privacyVisible.value = true
}

async function handlePrivacyRequest(): Promise<void> {
  if (!detail.value) return
  const reason = privacyReason.value.trim()
  if (reason.length < 4) {
    ElMessage.warning('申请原因至少 4 个字')
    return
  }
  privacySaving.value = true
  try {
    await createPrivacyRequest(
      { consultation_id: detail.value.id, request_type: privacyType.value, reason },
      newIdempotencyKey(),
    )
    privacyVisible.value = false
    privacyReason.value = ''
    ElMessage.success('隐私处理申请已提交，等待管理员审批')
    await loadPrivacyRequests()
  } catch (error) {
    const apiError = toApiError(error)
    ElMessage.error(apiError.message)
    if (apiError.status === 409) await loadPrivacyRequests()
  } finally { privacySaving.value = false }
}

async function handleWithdrawPrivacy(row: PrivacyRequest): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `确定撤回隐私处理申请 #${row.id} 吗？撤回后可重新提交申请。`,
      '撤回隐私申请',
      { type: 'warning', confirmButtonText: '撤回申请', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await withdrawPrivacyRequest(row.id, newIdempotencyKey())
    ElMessage.success('隐私处理申请已撤回')
    await loadPrivacyRequests()
  } catch (error) {
    const apiError = toApiError(error)
    ElMessage.error(apiError.message)
    if (apiError.status === 409) await loadPrivacyRequests()
  }
}

async function handleClaim(): Promise<void> {
  if (!detail.value || claimSaving.value) return
  claimSaving.value = true
  actionError.value = ''
  try {
    await claimConsultation(
      detail.value.id,
      { expected_version: detail.value.row_version },
      newIdempotencyKey(),
    )
    await refreshDetail()
    ElMessage.success('已认领')
  } catch (error) {
    actionError.value = toApiError(error).message
  } finally {
    claimSaving.value = false
  }
}

// 办理动作接口只返回变更摘要；每次成功后重取完整详情，避免局部响应覆盖详情数据。
async function refreshDetail(): Promise<void> {
  if (!detail.value) return
  detail.value = await fetchUnitConsultation(detail.value.id)
}

async function handleProgress(): Promise<void> {
  if (!detail.value) return
  if (progressBody.value.trim().length < 2) {
    ElMessage.warning('进展内容至少 2 个字')
    return
  }
  progressSaving.value = true
  try {
    await publishProgress(detail.value.id, {
      content: progressBody.value.trim(),
      public_body: progressPublicBody.value.trim() || undefined,
    }, newIdempotencyKey())
    progressVisible.value = false; progressBody.value = ''; progressPublicBody.value = ''
    ElMessage.success('已发布进展')
    await refreshDetail()
  } catch (error) { ElMessage.error(toApiError(error).message) } finally { progressSaving.value = false }
}

async function handleReply(): Promise<void> {
  if (!detail.value) return
  if (replyBody.value.trim().length < 2) {
    ElMessage.warning('答复正文至少 2 个字')
    return
  }
  replySaving.value = true
  try {
    await finalReply(detail.value.id, {
      content: replyBody.value.trim(),
      public_body: replyPublicBody.value.trim() || undefined,
    }, newIdempotencyKey())
    replyVisible.value = false; replyBody.value = ''; replyPublicBody.value = ''
    ElMessage.success('已答复并办结')
    await refreshDetail()
  } catch (error) { ElMessage.error(toApiError(error).message) } finally { replySaving.value = false }
}

async function handleRectification(): Promise<void> {
  if (!detail.value || !rectificationDescription.value.trim()) return
  rectificationSaving.value = true
  try {
    await addRectification(
      detail.value.id,
      {
        description: rectificationDescription.value,
        expected_version: detail.value.row_version,
      },
      newIdempotencyKey(),
    )
    rectificationVisible.value = false
    rectificationDescription.value = ''
    await loadDetail()
    ElMessage.success('主动整改已提交')
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    rectificationSaving.value = false
  }
}

async function handleTransfer(): Promise<void> {
  if (!detail.value || !transferTargetId.value) return
  transferSaving.value = true
  try {
    await transferConsultation(detail.value.id, { target_user_id: transferTargetId.value, reason: transferReason.value }, newIdempotencyKey())
    transferVisible.value = false; transferReason.value = ''
    ElMessage.success('已转办')
    await refreshDetail()
  } catch (error) { ElMessage.error(toApiError(error).message) } finally { transferSaving.value = false }
}

async function handleSupplement(): Promise<void> {
  if (!detail.value) return
  supplementSaving.value = true
  try {
    await supplementRequest(detail.value.id, { reason: supplementReason.value }, newIdempotencyKey())
    supplementVisible.value = false; supplementReason.value = ''
    ElMessage.success('已退回补充')
    await refreshDetail()
  } catch (error) { ElMessage.error(toApiError(error).message) } finally { supplementSaving.value = false }
}

async function handleWithdraw(): Promise<void> {
  if (!detail.value) return
  let reason = ''
  try {
    const result = await ElMessageBox.prompt(
      '撤销最终答复需要填写原因，咨询将回到办理中并重新计时。',
      '撤销答复',
      {
        confirmButtonText: '确认撤销',
        cancelButtonText: '取消',
        inputPlaceholder: '至少 4 个字',
        inputValidator: (value) => {
          const length = (value ?? '').trim().length
          return length >= 4 && length <= 200 ? true : '原因长度需为 4—200 个字'
        },
      },
    )
    reason = result.value.trim()
  } catch {
    return
  }
  try {
    await withdrawReply(detail.value.id, reason, newIdempotencyKey())
    ElMessage.success('已撤销答复')
    await refreshDetail()
  } catch (error) { ElMessage.error(toApiError(error).message) }
}

async function handleContact(): Promise<void> {
  if (!detail.value) return
  contactSaving.value = true
  try {
    await addContactRecord(detail.value.id, { method: contactMethod.value, result: contactResult.value, is_public: contactPublic.value }, newIdempotencyKey())
    contactVisible.value = false; contactResult.value = ''
    ElMessage.success('已记录')
    await refreshDetail()
  } catch (error) { ElMessage.error(toApiError(error).message) } finally { contactSaving.value = false }
}

async function handleClose(): Promise<void> {
  if (!detail.value) return
  try {
    await closeConsultation(detail.value.id, newIdempotencyKey())
    ElMessage.success('已关闭')
    await refreshDetail()
  } catch (error) { ElMessage.error(toApiError(error).message) }
}

async function handleReadPhone(): Promise<void> {
  if (!detail.value) return
  phoneLoading.value = true
  try { const result = await readPhone(detail.value.id); phoneNum.value = result.phone }
  catch (error) { ElMessage.error(toApiError(error).message) } finally { phoneLoading.value = false }
}

async function handleNominate(): Promise<void> {
  if (!detail.value) return
  const reason = faqReason.value.trim()
  if (reason.length < 4) {
    ElMessage.warning('申请原因至少 4 个字')
    return
  }
  faqSaving.value = true
  try { await nominateFaq(detail.value.id, reason, newIdempotencyKey()); faqVisible.value = false; faqReason.value = ''; ElMessage.success('已申请标记为常见问题') }
  catch (error) { ElMessage.error(toApiError(error).message) } finally { faqSaving.value = false }
}
</script>

<template>
  <div class="page-card" style="max-width: 860px; margin: 0 auto" v-loading="loading">
    <template v-if="detail">
      <div class="detail-heading">
        <h2>咨询 #{{ detail.id }}｜{{ detail.topic_name }}</h2>
        <el-tag :type="detail.status === 'supervising' ? 'danger' : 'primary'">{{ STATUS_LABELS[detail.status] ?? detail.status }}</el-tag>
      </div>

      <el-alert v-if="actionError" :title="actionError" type="error" :closable="false" style="margin-bottom: 12px" />

      <el-descriptions :column="narrow ? 1 : 2" border style="margin-bottom: 16px">
        <el-descriptions-item label="类型">{{ { consultation: '事务咨询', suggestion: '意见建议', complaint: '投诉举报', repair: '报修建议' }[detail.type] ?? detail.type }}</el-descriptions-item>
        <el-descriptions-item label="学生">
          <template v-if="detail.student">{{ detail.student.display_name ?? '匿名' }}｜{{ detail.student.student_no ?? '-' }}</template>
          <template v-else>匿名</template>
        </el-descriptions-item>
        <el-descriptions-item label="身份类别">{{ detail.student?.identity_category ?? '-' }}</el-descriptions-item>
        <el-descriptions-item label="学院">{{ detail.student?.unit_name ?? '-' }}</el-descriptions-item>
        <el-descriptions-item label="公开范围">{{ detail.visibility === 'public' ? '公开' : '受限' }}</el-descriptions-item>
        <el-descriptions-item label="阶段截止">{{ detail.stage_due_at ?? '-' }}</el-descriptions-item>
        <el-descriptions-item label="提交时间">{{ detail.created_at }}</el-descriptions-item>
      </el-descriptions>

      <el-card shadow="never" style="margin-bottom: 16px">
        <template #header>正文</template>
        <div style="white-space: pre-wrap">{{ detail.content }}</div>
        <div v-if="detail.images.length" style="display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap">
          <SecureImage v-for="img in detail.images" :key="img.image_id" :src="img.url ?? undefined"
            style="width: 100px; height: 100px; object-fit: cover; border-radius: 4px" fit="cover" />
        </div>
        <div class="muted" style="margin-top: 8px">
          {{ detail.identity_visible_to_unit ? '学生已授权查看身份' : '学生匿名提交' }}｜{{ detail.phone_included ? '已授权电话联系' : '未授权电话' }}
        </div>
      </el-card>

      <div class="action-bar">
        <el-button v-if="canClaim" type="primary" :loading="claimSaving" @click="handleClaim">认领</el-button>
        <template v-if="canAct">
          <el-button @click="progressVisible = true">发布进展</el-button>
          <el-button type="success" @click="replyVisible = true">最终答复</el-button>
          <el-button @click="transferVisible = true">转办</el-button>
          <el-button @click="supplementVisible = true">退回补充</el-button>
          <el-button @click="contactVisible = true">记录联系</el-button>
          <el-button v-if="detail.phone_included" :loading="phoneLoading" @click="handleReadPhone">读取电话</el-button>
          <el-button @click="handleClose">关闭</el-button>
        </template>
        <template v-if="detail.final_reply">
          <el-button @click="handleWithdraw">撤销答复</el-button>
        </template>
        <el-button v-if="canRectify" type="warning" @click="rectificationVisible = true">提交主动整改</el-button>
        <el-button v-if="detail.status === 'closed' && detail.visibility === 'public'" @click="faqVisible = true">标记常见问题</el-button>
        <el-button
          v-if="canRequestPrivacy"
          type="warning"
          plain
          :disabled="hasPendingPrivacy"
          @click="openPrivacyDialog"
        >
          申请隐私处理
        </el-button>
        <div v-if="phoneNum" class="muted">电话：{{ phoneNum }}</div>
      </div>

      <el-card v-if="progressVisible" shadow="never" style="margin-bottom: 16px">
        <template #header>发布阶段进展</template>
        <el-form label-position="top">
          <el-form-item label="进展内容（2-500 字）">
            <el-input v-model="progressBody" type="textarea" :rows="4" maxlength="500" show-word-limit />
          </el-form-item>
          <el-form-item label="公开版本（选填，留空则与内部内容相同）">
            <el-input v-model="progressPublicBody" type="textarea" :rows="3" maxlength="500" show-word-limit placeholder="将展示在公开厅；留空则公开与内部内容相同" />
          </el-form-item>
          <el-button type="primary" :loading="progressSaving" @click="handleProgress">发布</el-button>
          <el-button @click="progressVisible = false">取消</el-button>
        </el-form>
      </el-card>

      <el-card v-if="replyVisible" shadow="never" style="margin-bottom: 16px">
        <template #header>最终答复</template>
        <el-form label-position="top">
          <el-form-item label="答复正文（2-2000 字）">
            <el-input v-model="replyBody" type="textarea" :rows="6" maxlength="2000" show-word-limit />
          </el-form-item>
          <el-form-item label="公开版本（选填，留空则与内部内容相同）">
            <el-input v-model="replyPublicBody" type="textarea" :rows="3" maxlength="2000" show-word-limit placeholder="将展示在公开厅；留空则公开与内部内容相同" />
          </el-form-item>
          <el-button type="success" :loading="replySaving" @click="handleReply">提交答复并办结</el-button>
          <el-button @click="replyVisible = false">取消</el-button>
        </el-form>
      </el-card>

      <el-card v-if="rectificationVisible" shadow="never" style="margin-bottom: 16px">
        <template #header>提交主动整改</template>
        <el-form label-position="top">
          <el-form-item label="整改说明（2-500 字）">
            <el-input
              v-model="rectificationDescription"
              type="textarea"
              :rows="4"
              maxlength="500"
              show-word-limit
              placeholder="说明已采取的整改措施和后续安排"
            />
          </el-form-item>
          <el-button type="warning" :loading="rectificationSaving" :disabled="rectificationDescription.trim().length < 2" @click="handleRectification">提交整改</el-button>
          <el-button @click="rectificationVisible = false">取消</el-button>
        </el-form>
      </el-card>

      <el-card v-if="transferVisible" shadow="never" style="margin-bottom: 16px">
        <template #header>转办</template>
        <el-form label-position="top">
          <el-form-item label="目标经办人 ID">
            <el-input-number v-model="transferTargetId" :min="1" style="width: 200px" />
          </el-form-item>
          <el-form-item label="原因（4-200 字）">
            <el-input v-model="transferReason" type="textarea" :rows="2" maxlength="200" show-word-limit />
          </el-form-item>
          <el-button type="primary" :loading="transferSaving" @click="handleTransfer">确认转办</el-button>
          <el-button @click="transferVisible = false">取消</el-button>
        </el-form>
      </el-card>

      <el-card v-if="supplementVisible" shadow="never" style="margin-bottom: 16px">
        <template #header>退回补充</template>
        <el-form label-position="top">
          <el-form-item label="原因（4-200 字）">
            <el-input v-model="supplementReason" type="textarea" :rows="2" maxlength="200" show-word-limit />
          </el-form-item>
          <el-button type="primary" :loading="supplementSaving" @click="handleSupplement">退回</el-button>
          <el-button @click="supplementVisible = false">取消</el-button>
        </el-form>
      </el-card>

      <el-card v-if="contactVisible" shadow="never" style="margin-bottom: 16px">
        <template #header>记录联系</template>
        <el-form label-position="top">
          <el-form-item label="方式">
            <el-select v-model="contactMethod" style="width: 160px">
              <el-option v-for="(label, key) in METHODS" :key="key" :label="label" :value="key" />
            </el-select>
          </el-form-item>
          <el-form-item label="结果（2-500 字）">
            <el-input v-model="contactResult" type="textarea" :rows="3" maxlength="500" show-word-limit />
          </el-form-item>
          <el-checkbox v-model="contactPublic">公开联系记录</el-checkbox>
          <el-button type="primary" :loading="contactSaving" style="margin-top: 8px" @click="handleContact">保存</el-button>
          <el-button @click="contactVisible = false">取消</el-button>
        </el-form>
      </el-card>

      <el-card v-if="faqVisible" shadow="never" style="margin-bottom: 16px">
        <template #header>标记常见问题</template>
        <el-input v-model="faqReason" type="textarea" :rows="3" maxlength="200" show-word-limit placeholder="申请原因" />
        <el-button type="primary" :loading="faqSaving" style="margin-top: 8px" @click="handleNominate">提交申请</el-button>
        <el-button @click="faqVisible = false">取消</el-button>
      </el-card>

      <el-card v-if="canRequestPrivacy || privacyRequests.length" shadow="never" style="margin-bottom: 16px">
        <template #header>隐私处理申请（本人提交）</template>
        <p v-if="canRequestPrivacy" class="muted privacy-tip">
          本单位的已办结公开咨询如包含不宜公开展示的信息，可申请打码或转为受限可见，需管理员审批后生效。
        </p>
        <el-alert
          v-if="hasPendingPrivacy"
          title="已有待审批的隐私处理申请，请等待管理员处理。"
          type="warning"
          :closable="false"
          show-icon
          style="margin-bottom: 12px"
        />
        <el-table v-if="privacyRequests.length" :data="privacyRequests" size="small" border>
          <el-table-column label="编号" width="70">
            <template #default="{ row }: { row: PrivacyRequest }">#{{ row.id }}</template>
          </el-table-column>
          <el-table-column label="申请类型" width="130">
            <template #default="{ row }: { row: PrivacyRequest }">
              {{ PRIVACY_TYPE_LABELS[row.request_type] ?? row.request_type }}
            </template>
          </el-table-column>
          <el-table-column prop="reason" label="申请原因" min-width="180" />
          <el-table-column label="状态" width="90">
            <template #default="{ row }: { row: PrivacyRequest }">
              <el-tag :type="privacyStatusTag(row.status)">
                {{ PRIVACY_STATUS_LABELS[row.status] ?? row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="提交时间" width="170">
            <template #default="{ row }: { row: PrivacyRequest }">{{ row.created_at }}</template>
          </el-table-column>
          <el-table-column label="审批意见" min-width="180">
            <template #default="{ row }: { row: PrivacyRequest }">
              <span v-if="row.decision_reason">{{ row.decision_reason }}</span>
              <span v-else class="muted">—</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="110">
            <template #default="{ row }: { row: PrivacyRequest }">
              <el-button
                v-if="row.status === 'pending'"
                link
                type="warning"
                @click="handleWithdrawPrivacy(row)"
              >
                撤回申请
              </el-button>
              <span v-else class="muted">—</span>
            </template>
          </el-table-column>
        </el-table>
        <div v-else class="muted">暂无隐私处理申请</div>
      </el-card>

      <el-card v-if="detail.final_reply" shadow="never" style="margin-bottom: 16px">
        <template #header>正式答复</template>
        <div style="white-space: pre-wrap">{{ detail.final_reply }}</div>
      </el-card>

      <el-card v-if="detail.rectifications.length" shadow="never" style="margin-bottom: 16px">
        <template #header>整改记录</template>
        <el-timeline>
          <el-timeline-item v-for="item in detail.rectifications" :key="item.id" :timestamp="item.created_at" placement="top">
            <div>第 {{ item.round }} 轮｜{{ item.initiator === 'unit' ? '单位主动整改' : '学生反馈未解决' }}</div>
            <div style="white-space: pre-wrap; margin-top: 4px">{{ item.description }}</div>
            <div v-if="item.resolution" class="muted" style="white-space: pre-wrap; margin-top: 4px">处理结果：{{ item.resolution }}</div>
          </el-timeline-item>
        </el-timeline>
      </el-card>

      <el-card v-if="detail.events.length" shadow="never" style="margin-bottom: 16px">
        <template #header>时间线</template>
        <el-timeline>
          <el-timeline-item v-for="event in detail.events" :key="event.id" :timestamp="event.created_at" placement="top">
            <span>{{ event.body ?? event.public_body ?? event.event_type }}</span>
            <div v-if="event.reason" class="muted">原因：{{ event.reason }}</div>
          </el-timeline-item>
        </el-timeline>
      </el-card>

      <el-dialog v-model="privacyVisible" title="申请隐私处理" width="560px">
        <p class="muted privacy-tip">仅已办结且公开的咨询可以申请隐私处理，管理员审批通过后生效。</p>
        <el-form label-position="top">
          <el-form-item label="申请类型" required>
            <el-radio-group v-model="privacyType">
              <el-radio value="redact">申请打码</el-radio>
              <el-radio value="visibility_change">转为受限可见</el-radio>
            </el-radio-group>
          </el-form-item>
          <p class="muted privacy-tip">
            {{
              privacyType === 'redact'
                ? '打码后由管理员填写遮挡后的公开正文，内部原文保持不变。'
                : '转为受限可见后，该咨询将从公开大厅移除，仅授权角色可见。'
            }}
          </p>
          <el-form-item label="申请原因（4-200 字）" required>
            <el-input
              v-model="privacyReason"
              type="textarea"
              :rows="4"
              maxlength="200"
              show-word-limit
              placeholder="请说明需要处理的内容及原因，至少 4 个字"
            />
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="privacyVisible = false">取消</el-button>
          <el-button
            type="primary"
            :loading="privacySaving"
            :disabled="privacyReason.trim().length < 4"
            @click="handlePrivacyRequest"
          >
            提交申请
          </el-button>
        </template>
      </el-dialog>

      <el-button @click="router.back">返回</el-button>
    </template>
  </div>
</template>

<style scoped>
.detail-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}

.detail-heading h2 {
  margin: 0;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.action-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.privacy-tip {
  margin: 0 0 8px;
  line-height: 1.6;
}

@media (max-width: 640px) {
  .detail-heading h2 {
    font-size: 19px;
  }

  .action-bar .el-button {
    margin-left: 0;
  }
}
</style>
