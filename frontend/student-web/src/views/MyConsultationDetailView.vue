<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'

import { newIdempotencyKey, toApiError } from '@/api/client'
import SecureImage from '@/components/SecureImage.vue'
import {
  addEvaluation,
  addFollowUpEvaluation,
  addMessage,
  addRectification,
  cancelConsultation,
  confirmResolved,
  fetchMyConsultation,
  updateConsultation,
} from '@/api/consultation'
import {
  createPrivacyRequest,
  listPrivacyRequests,
  withdrawPrivacyRequest,
} from '@/api/privacy'
import type {
  ConsultationDetail,
  PrivacyRequest,
  PrivacyRequestType,
  TimelineEvent,
} from '@/types/api'

const route = useRoute()
const router = useRouter()
const id = Number(route.params.id)

const detail = ref<ConsultationDetail | null>(null)
const loading = ref(false)
const messageText = ref('')
const sending = ref(false)

const evaluationVisible = ref(false)
const evalRating = ref(5)
const evalComment = ref('')
const evalPublic = ref(true)
const evalSaving = ref(false)

const followUpVisible = ref(false)
const followUpRating = ref(5)
const followUpComment = ref('')
const followUpPublic = ref(false)
const followUpSaving = ref(false)

const rectVisible = ref(false)
const rectDesc = ref('')
const rectSaving = ref(false)

const editVisible = ref(false)
const editContent = ref('')
const editSaving = ref(false)

const privacyRequests = ref<PrivacyRequest[]>([])
const privacyVisible = ref(false)
const privacyType = ref<PrivacyRequestType>('redact')
const privacyReason = ref('')
const privacySaving = ref(false)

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

const canEdit = computed(() => detail.value?.status === 'pending' && !detail.value?.claimed)
const canRequestPrivacy = computed(
  () => !!detail.value && detail.value.status === 'closed' && detail.value.visibility === 'public',
)
const hasPendingPrivacy = computed(() =>
  privacyRequests.value.some((request) => request.status === 'pending'),
)

function privacyStatusTag(status: string): 'warning' | 'success' | 'danger' | 'info' {
  if (status === 'pending') return 'warning'
  if (status === 'approved') return 'success'
  if (status === 'rejected') return 'danger'
  return 'info'
}
const canCancel = computed(() => detail.value?.status === 'pending')
const canAddMessage = computed(() => detail.value && detail.value.status !== 'cancelled')
const canEvaluate = computed(() => {
  if (!detail.value) return false
  return (
    detail.value.status === 'closed' &&
    !detail.value.evaluations.some((ev) => ev.kind === 'initial')
  )
})
const canFollowUp = computed(() => {
  if (!detail.value) return false
  return (
    detail.value.status === 'closed' &&
    detail.value.evaluations.some((ev) => ev.kind === 'initial') &&
    !detail.value.evaluations.some((ev) => ev.kind === 'follow_up')
  )
})
const canRectify = computed(() => detail.value?.status === 'closed')
const canConfirmResolved = computed(() => {
  if (!detail.value) return false
  const last = detail.value.rectifications.at(-1)
  return detail.value.status === 'closed' && !!last && last.resolution && !last.resolved_at
})

const statusLabel: Record<string, string> = {
  pending: '待受理',
  processing: '办理中',
  supervising: '办理中',
  closed: '已办结',
  cancelled: '已取消',
}

const contactMethodLabel: Record<string, string> = {
  phone: '电话',
  sms: '短信',
  email: '邮件',
  onsite: '现场',
  other: '其他',
}

onMounted(async () => {
  await loadDetail()
})

async function loadDetail(): Promise<void> {
  loading.value = true
  try {
    detail.value = await fetchMyConsultation(id)
    await loadPrivacyRequests()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    loading.value = false
  }
}

async function loadPrivacyRequests(): Promise<void> {
  try {
    const page = await listPrivacyRequests({
      consultation_id: id,
      page: 1,
      page_size: 100,
    })
    privacyRequests.value = page.items
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  }
}

function openPrivacyDialog(): void {
  if (!canRequestPrivacy.value || hasPendingPrivacy.value) return
  privacyType.value = 'redact'
  privacyReason.value = ''
  privacyVisible.value = true
}

async function submitPrivacyRequest(): Promise<void> {
  if (!detail.value) return
  const reason = privacyReason.value.trim()
  if (reason.length < 4) {
    ElMessage.warning('申请原因至少 4 个字')
    return
  }
  privacySaving.value = true
  try {
    await createPrivacyRequest(
      {
        consultation_id: detail.value.id,
        request_type: privacyType.value,
        reason,
      },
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
  } finally {
    privacySaving.value = false
  }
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

const events = computed<TimelineEvent[]>(() => detail.value?.events ?? [])

async function handleCancel(): Promise<void> {
  if (!detail.value) return
  try {
    detail.value = await cancelConsultation(detail.value.id)
    ElMessage.success('已取消')
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  }
}

async function handleSendMessage(): Promise<void> {
  if (!messageText.value || !detail.value) return
  sending.value = true
  try {
    detail.value = await addMessage(detail.value.id, { body: messageText.value }, newIdempotencyKey())
    messageText.value = ''
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    sending.value = false
  }
}

async function handleEvaluation(): Promise<void> {
  if (!detail.value) return
  evalSaving.value = true
  try {
    detail.value = await addEvaluation(
      detail.value.id,
      { rating: evalRating.value, comment: evalComment.value || undefined, is_public: evalPublic.value },
      newIdempotencyKey(),
    )
    evaluationVisible.value = false
    ElMessage.success('评价已提交')
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    evalSaving.value = false
  }
}

async function handleFollowUp(): Promise<void> {
  if (!detail.value) return
  followUpSaving.value = true
  try {
    detail.value = await addFollowUpEvaluation(
      detail.value.id,
      { rating: followUpRating.value, comment: followUpComment.value || undefined, is_public: followUpPublic.value },
      newIdempotencyKey(),
    )
    followUpVisible.value = false
    ElMessage.success('追评已提交')
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    followUpSaving.value = false
  }
}

async function handleRectification(): Promise<void> {
  if (!detail.value) return
  rectSaving.value = true
  try {
    detail.value = await addRectification(
      detail.value.id,
      { description: rectDesc.value },
      newIdempotencyKey(),
    )
    rectVisible.value = false
    rectDesc.value = ''
    ElMessage.success('整改已提交')
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    rectSaving.value = false
  }
}

async function handleConfirmResolved(): Promise<void> {
  if (!detail.value) return
  try {
    detail.value = await confirmResolved(detail.value.id, newIdempotencyKey())
    ElMessage.success('已确认解决')
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  }
}

async function handleEdit(): Promise<void> {
  if (!detail.value) return
  editSaving.value = true
  try {
    detail.value = await updateConsultation(detail.value.id, {
      content: editContent.value,
      image_ids: detail.value.images.map((img) => img.image_id),
    })
    editVisible.value = false
    ElMessage.success('已更新')
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    editSaving.value = false
  }
}
</script>

<template>
  <div class="page-card" style="max-width: 860px; margin: 0 auto" v-loading="loading">
    <template v-if="detail">
      <div style="display: flex; justify-content: space-between; align-items: center">
        <h2>咨询 #{{ detail.id }}</h2>
        <el-tag :type="detail.status === 'cancelled' ? 'info' : ''">
          {{ statusLabel[detail.status] ?? detail.status }}
        </el-tag>
      </div>

      <el-descriptions :column="2" border style="margin-bottom: 16px">
        <el-descriptions-item label="类型">
          {{ { consultation: '事务咨询', suggestion: '意见建议', complaint: '投诉举报', repair: '报修建议' }[detail.type] ?? detail.type }}
        </el-descriptions-item>
        <el-descriptions-item label="主题">{{ detail.topic_name }}</el-descriptions-item>
        <el-descriptions-item label="受理单位">{{ detail.unit_name }}</el-descriptions-item>
        <el-descriptions-item label="公开范围">{{ detail.visibility === 'public' ? '公开' : '受限' }}</el-descriptions-item>
        <el-descriptions-item label="提交时间">{{ detail.created_at }}</el-descriptions-item>
        <el-descriptions-item label="版本">{{ detail.row_version }}</el-descriptions-item>
      </el-descriptions>

      <el-card shadow="never" style="margin-bottom: 16px">
        <template #header>正文</template>
        <div style="white-space: pre-wrap">{{ detail.content }}</div>
        <div v-if="detail.images.length" style="display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap">
          <SecureImage
            v-for="img in detail.images"
            :key="img.image_id"
            :src="img.url ?? undefined"
            style="width: 100px; height: 100px; object-fit: cover; border-radius: 4px"
            fit="cover"
          />
        </div>
      </el-card>

      <div v-if="canCancel" style="margin-bottom: 16px">
        <el-popconfirm title="确定取消该咨询？取消后不可恢复。" @confirm="handleCancel">
          <template #reference>
            <el-button type="danger" plain>取消咨询</el-button>
          </template>
        </el-popconfirm>
      </div>

      <div v-if="canEdit && !editVisible" style="margin-bottom: 16px">
        <el-button @click="editContent = detail.content; editVisible = true">编辑咨询</el-button>
      </div>

      <div v-if="editVisible" style="margin-bottom: 16px">
        <el-input v-model="editContent" type="textarea" :rows="4" maxlength="1000" show-word-limit />
        <el-button style="margin-top: 8px" type="primary" :loading="editSaving" @click="handleEdit">保存</el-button>
        <el-button @click="editVisible = false">取消</el-button>
      </div>

      <el-card shadow="never" style="margin-bottom: 16px">
        <template #header>时间线</template>
        <el-timeline>
          <el-timeline-item
            v-for="event in events"
            :key="event.id"
            :timestamp="event.created_at"
            placement="top"
          >
            <template v-if="event.event_type === 'created'">📝 发起咨询</template>
            <template v-else-if="event.event_type === 'claimed'">✅ 已认领</template>
            <template v-else-if="event.event_type === 'closed'">🏁 已办结</template>
            <template v-else-if="event.event_type === 'cancelled'">❌ 已取消</template>
            <template v-else-if="event.event_type === 'contact_record'">
              📞 联系结果
              <el-tag v-if="event.method" size="small" style="margin-left: 6px">
                {{ contactMethodLabel[event.method] ?? event.method }}
              </el-tag>
              <el-tag v-if="event.is_public === false" size="small" type="info" style="margin-left: 4px">非公开</el-tag>
            </template>
            <template v-else>{{ event.event_type }}</template>
            <div v-if="event.text" style="margin-top: 4px; color: #606266">{{ event.text }}</div>
            <div v-if="event.reason" class="muted">原因：{{ event.reason }}</div>
          </el-timeline-item>
        </el-timeline>
      </el-card>

      <template v-if="detail.final_reply">
        <el-card shadow="never" style="margin-bottom: 16px">
          <template #header>正式答复</template>
          <div style="white-space: pre-wrap">{{ detail.final_reply }}</div>
        </el-card>
      </template>

      <el-card
        v-if="canRequestPrivacy || privacyRequests.length"
        shadow="never"
        style="margin-bottom: 16px"
      >
        <template #header>
          <div class="privacy-card-header">
            <span>隐私处理申请</span>
            <el-button
              v-if="canRequestPrivacy"
              type="warning"
              plain
              size="small"
              :disabled="hasPendingPrivacy"
              @click="openPrivacyDialog"
            >
              申请隐私处理
            </el-button>
          </div>
        </template>
        <p v-if="canRequestPrivacy" class="muted privacy-tip">
          已办结且公开的咨询如包含不宜公开展示的信息，可申请打码或转为受限可见，需管理员审批后生效。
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
            <template #default="{ row }: { row: PrivacyRequest }">
              {{ row.created_at }}
            </template>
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

      <el-card v-if="detail.contact_records.length" shadow="never" style="margin-bottom: 16px">
        <template #header>联系结果</template>
        <div v-for="record in detail.contact_records" :key="record.id" style="margin-bottom: 10px">
          <el-tag size="small">{{ contactMethodLabel[record.method] ?? record.method }}</el-tag>
          <el-tag size="small" :type="record.is_public ? 'success' : 'info'" style="margin-left: 6px">
            {{ record.is_public ? '公开' : '非公开' }}
          </el-tag>
          <div style="margin-top: 4px; white-space: pre-wrap">{{ record.result }}</div>
          <div class="muted" style="font-size: 12px; margin-top: 2px">{{ record.created_at }}</div>
        </div>
      </el-card>

      <el-card v-if="detail.evaluations.length" shadow="never" style="margin-bottom: 16px">
        <template #header>评价</template>
        <div v-for="ev in detail.evaluations" :key="ev.id" style="margin-bottom: 8px">
          <el-rate :model-value="ev.rating" disabled show-score />
          <span v-if="ev.comment" style="margin-left: 8px">{{ ev.comment }}</span>
          <span class="muted" style="margin-left: 8px">{{ ev.kind === 'initial' ? '初评' : '追评' }}</span>
        </div>
      </el-card>

      <div style="display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 16px">
        <el-button v-if="canEvaluate" type="primary" @click="evaluationVisible = true">评价</el-button>
        <el-button v-if="canFollowUp" @click="followUpVisible = true">追评</el-button>
        <el-button v-if="canRectify" @click="rectVisible = true">提交整改</el-button>
        <el-button v-if="canConfirmResolved" type="success" @click="handleConfirmResolved">确认已解决</el-button>
      </div>

      <el-card v-if="evaluationVisible" shadow="never" style="margin-bottom: 16px">
        <template #header>评价</template>
        <el-form label-position="top">
          <el-form-item label="评分">
            <el-rate v-model="evalRating" />
          </el-form-item>
          <el-form-item label="评语（选填）">
            <el-input v-model="evalComment" type="textarea" :rows="3" maxlength="500" show-word-limit />
          </el-form-item>
          <div class="form-action-row">
            <el-checkbox v-model="evalPublic">公开评价</el-checkbox>
            <div class="form-action-buttons">
              <el-button type="primary" :loading="evalSaving" @click="handleEvaluation">提交</el-button>
              <el-button @click="evaluationVisible = false">取消</el-button>
            </div>
          </div>
        </el-form>
      </el-card>

      <el-card v-if="followUpVisible" shadow="never" style="margin-bottom: 16px">
        <template #header>追评</template>
        <el-form label-position="top">
          <el-form-item label="评分">
            <el-rate v-model="followUpRating" />
          </el-form-item>
          <el-form-item label="评语（选填）">
            <el-input v-model="followUpComment" type="textarea" :rows="3" maxlength="500" show-word-limit />
          </el-form-item>
          <div class="form-action-row">
            <el-checkbox v-model="followUpPublic">公开追评</el-checkbox>
            <div class="form-action-buttons">
              <el-button type="primary" :loading="followUpSaving" @click="handleFollowUp">提交追评</el-button>
              <el-button @click="followUpVisible = false">取消</el-button>
            </div>
          </div>
        </el-form>
      </el-card>

      <el-card v-if="rectVisible" shadow="never" style="margin-bottom: 16px">
        <template #header>提交整改说明</template>
        <el-input v-model="rectDesc" type="textarea" :rows="3" maxlength="500" show-word-limit placeholder="说明还需要整改的事项" />
        <div class="form-action-row" style="margin-top: 12px">
          <div class="form-action-buttons">
            <el-button type="primary" :loading="rectSaving" @click="handleRectification">提交</el-button>
            <el-button @click="rectVisible = false">取消</el-button>
          </div>
        </div>
      </el-card>

      <el-card v-if="canAddMessage" shadow="never" style="margin-bottom: 16px">
        <template #header>追加消息</template>
        <el-input
          v-model="messageText"
          type="textarea"
          :rows="3"
          maxlength="500"
          show-word-limit
          placeholder="补充说明或上传补充材料说明"
        />
        <div class="form-action-row" style="margin-top: 12px">
          <div class="form-action-buttons">
            <el-button type="primary" :loading="sending" :disabled="!messageText" @click="handleSendMessage">
              发送
            </el-button>
          </div>
        </div>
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
            @click="submitPrivacyRequest"
          >
            提交申请
          </el-button>
        </template>
      </el-dialog>

      <div>
        <el-button @click="router.back">返回</el-button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.privacy-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.privacy-tip {
  margin: 0 0 8px;
  line-height: 1.6;
}

.form-action-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.form-action-buttons {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.form-action-buttons :deep(.el-button + .el-button) {
  margin-left: 0;
}
</style>
