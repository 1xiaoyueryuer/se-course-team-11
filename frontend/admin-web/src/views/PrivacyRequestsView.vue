<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import {
  decidePrivacyRequest,
  fetchPrivacyPublicText,
  fetchPrivacyRedactionPreview,
  listPrivacyRequests,
  type PrivacyDecisionBody,
} from '@/api/privacy'
import type { PrivacyRequest } from '@/types/api'
import { formatDateTime, REASON_MIN_LENGTH, roleLabel } from '@/utils/prompt'

const TYPE_LABELS: Record<string, string> = {
  redact: '申请打码',
  visibility_change: '转为受限可见',
}

const STATUS_LABELS: Record<string, string> = {
  pending: '待审批',
  approved: '已通过',
  rejected: '已驳回',
  withdrawn: '已撤回',
}

interface ProgressDraft {
  eventId: number
  current: string
  text: string
}

const query = reactive({
  page: 1,
  page_size: 20,
  status: '',
})

const items = ref<PrivacyRequest[]>([])
const total = ref(0)
const loading = ref(false)
const errorMessage = ref('')

const decisionForm = reactive({
  visible: false,
  request: null as PrivacyRequest | null,
  status: 'approved' as 'approved' | 'rejected',
  decisionReason: '',
  redactedContent: '',
  redactedFinalReply: '',
  hasFinalReply: false,
  progressItems: [] as ProgressDraft[],
  loadingPublicText: false,
  publicTextError: '',
  submitting: false,
  error: '',
})

const needsRedactedContent = computed(
  () =>
    decisionForm.request?.request_type === 'redact' &&
    decisionForm.status === 'approved',
)

const decisionTitle = computed(() => {
  if (!decisionForm.request) return '审批隐私申请'
  const type = TYPE_LABELS[decisionForm.request.request_type] ?? decisionForm.request.request_type
  return decisionForm.status === 'approved' ? `通过：${type}` : `驳回：${type}`
})

const decisionHint = computed(() => {
  if (decisionForm.status === 'rejected') {
    return '驳回后不会修改公开内容或可见范围，驳回原因会保留在申请记录中。'
  }
  if (decisionForm.request?.request_type === 'redact') {
    return '通过后，系统会用你填写的遮挡后文本更新公开正文，并同步公开阶段进展与最终答复；内部原文保持不变，并记录前后值与公开版本变更事件。'
  }
  return '通过后，该咨询将转为受限可见并从公开大厅移除，并发布公开版本变更事件。'
})

const decisionValid = computed(() => {
  const reasonLength = decisionForm.decisionReason.trim().length
  if (reasonLength < REASON_MIN_LENGTH || reasonLength > 200) return false
  if (needsRedactedContent.value) {
    const contentLength = decisionForm.redactedContent.trim().length
    if (contentLength < 1 || contentLength > 1000) return false
    if (
      decisionForm.progressItems.some((item) => {
        const length = item.text.trim().length
        return length < 1 || length > 2000
      })
    ) {
      return false
    }
    if (decisionForm.hasFinalReply) {
      const length = decisionForm.redactedFinalReply.trim().length
      if (length < 1 || length > 2000) return false
    }
  }
  return !decisionForm.submitting
})

onMounted(load)

async function load(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    const page = await listPrivacyRequests({
      page: query.page,
      page_size: query.page_size,
      status: query.status || undefined,
    })
    items.value = page.items
    total.value = page.total
  } catch (error) {
    errorMessage.value = toApiError(error).message
  } finally {
    loading.value = false
  }
}

function search(): void {
  query.page = 1
  void load()
}

function pageChanged(page: number): void {
  query.page = page
  void load()
}

function sizeChanged(size: number): void {
  query.page_size = size
  query.page = 1
  void load()
}

function statusTag(status: string): 'warning' | 'success' | 'danger' | 'info' {
  if (status === 'pending') return 'warning'
  if (status === 'approved') return 'success'
  if (status === 'rejected') return 'danger'
  return 'info'
}

function openDecision(row: PrivacyRequest, status: 'approved' | 'rejected'): void {
  Object.assign(decisionForm, {
    visible: true,
    request: row,
    status,
    decisionReason: '',
    redactedContent: '',
    redactedFinalReply: '',
    hasFinalReply: false,
    progressItems: [],
    loadingPublicText: false,
    publicTextError: '',
    submitting: false,
    error: '',
  })
  if (status === 'approved' && row.request_type === 'redact') {
    void loadPublicText(row)
  }
}

async function loadPublicText(row: PrivacyRequest): Promise<void> {
  if (decisionForm.request?.id !== row.id) return
  decisionForm.loadingPublicText = true
  decisionForm.publicTextError = ''
  try {
    const preview = await fetchPrivacyRedactionPreview(row.id)
    if (decisionForm.request?.id !== row.id) return
    decisionForm.redactedContent =
      preview.public_content.suggested || preview.public_content.current
    decisionForm.hasFinalReply = preview.final_reply !== null
    decisionForm.redactedFinalReply = preview.final_reply
      ? preview.final_reply.suggested || preview.final_reply.current
      : ''
    decisionForm.progressItems = preview.progress_events.map((item) => ({
      eventId: item.event_id,
      current: item.current,
      text: item.suggested || item.current,
    }))
  } catch (error) {
    if (decisionForm.request?.id !== row.id) return
    try {
      const text = await fetchPrivacyPublicText(row.consultation_id)
      if (decisionForm.request?.id === row.id) {
        decisionForm.redactedContent = text
        decisionForm.publicTextError = `无法加载打码预览：${toApiError(error).message}；已加载当前公开正文，阶段进展与最终答复将在提交时按敏感模式自动遮挡`
      }
    } catch (fallbackError) {
      if (decisionForm.request?.id === row.id) {
        decisionForm.publicTextError = `无法自动加载当前公开正文：${toApiError(fallbackError).message}，请手动填写`
      }
    }
  } finally {
    if (decisionForm.request?.id === row.id) {
      decisionForm.loadingPublicText = false
    }
  }
}

async function submitDecision(): Promise<void> {
  if (!decisionForm.request || !decisionValid.value) return
  decisionForm.submitting = true
  decisionForm.error = ''
  try {
    const body: PrivacyDecisionBody = {
      status: decisionForm.status,
      decision_reason: decisionForm.decisionReason.trim(),
    }
    if (needsRedactedContent.value) {
      body.redacted_content = decisionForm.redactedContent.trim()
      if (decisionForm.progressItems.length > 0) {
        body.redacted_progress = Object.fromEntries(
          decisionForm.progressItems.map((item) => [item.eventId, item.text.trim()]),
        )
      }
      if (decisionForm.hasFinalReply) {
        body.redacted_final_reply = decisionForm.redactedFinalReply.trim()
      }
    }
    await decidePrivacyRequest(decisionForm.request.id, body)
    const request = decisionForm.request
    decisionForm.visible = false
    if (decisionForm.status === 'rejected') {
      ElMessage.success('已驳回该隐私申请')
    } else if (request.request_type === 'redact') {
      ElMessage.success('已通过并更新公开版本正文')
    } else {
      ElMessage.success('已通过并转为受限可见，该咨询已从公开大厅移除')
    }
    await load()
  } catch (error) {
    const apiError = toApiError(error)
    const fields = Object.values(apiError.fieldErrors)
    decisionForm.error = fields.length
      ? `${apiError.message}：${fields.join('；')}`
      : apiError.message
    if (apiError.status === 409) await load()
  } finally {
    decisionForm.submitting = false
  }
}
</script>

<template>
  <div class="privacy-requests-panel">
    <p class="muted notice">
      学生本人或目标单位经办人可对已办结且公开的咨询申请打码或转为受限可见。管理员审批通过后才会修改公开版本；打码需填写遮挡后的公开正文，所有审批结果均保留原因与时间线记录。
    </p>

    <div class="toolbar">
      <el-select v-model="query.status" style="width: 150px" @change="search">
        <el-option label="全部状态" value="" />
        <el-option label="待审批" value="pending" />
        <el-option label="已通过" value="approved" />
        <el-option label="已驳回" value="rejected" />
        <el-option label="已撤回" value="withdrawn" />
      </el-select>
      <span class="muted">共 {{ total }} 条申请</span>
      <div class="spacer" />
      <el-button @click="load">刷新</el-button>
    </div>

    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      style="margin-bottom: 12px"
    />

    <el-table v-loading="loading" :data="items" border stripe empty-text="暂无隐私申请">
      <el-table-column label="申请编号" width="84">
        <template #default="{ row }: { row: PrivacyRequest }">#{{ row.id }}</template>
      </el-table-column>
      <el-table-column label="关联咨询" width="110">
        <template #default="{ row }: { row: PrivacyRequest }">
          <router-link
            :to="{ name: 'consultation-detail', params: { id: row.consultation_id } }"
            class="link"
          >
            咨询 #{{ row.consultation_id }}
          </router-link>
        </template>
      </el-table-column>
      <el-table-column label="申请人" width="170">
        <template #default="{ row }: { row: PrivacyRequest }">
          <div class="applicant-name">{{ row.requester_name ?? '—' }}</div>
          <div class="muted applicant-meta">
            {{ roleLabel(row.requester_role) }} #{{ row.requester_id }}
          </div>
        </template>
      </el-table-column>
      <el-table-column label="申请类型" width="130">
        <template #default="{ row }: { row: PrivacyRequest }">
          {{ TYPE_LABELS[row.request_type] ?? row.request_type }}
        </template>
      </el-table-column>
      <el-table-column label="申请原因" min-width="200">
        <template #default="{ row }: { row: PrivacyRequest }">
          <div class="reason-text">{{ row.reason }}</div>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }: { row: PrivacyRequest }">
          <el-tag :type="statusTag(row.status)">
            {{ STATUS_LABELS[row.status] ?? row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="申请时间" width="150">
        <template #default="{ row }: { row: PrivacyRequest }">
          {{ formatDateTime(row.created_at) }}
        </template>
      </el-table-column>
      <el-table-column label="审批结果" min-width="200">
        <template #default="{ row }: { row: PrivacyRequest }">
          <template v-if="row.status === 'pending'">
            <span class="muted">尚未审批</span>
          </template>
          <template v-else>
            <div>
              {{ formatDateTime(row.decided_at) }}
              <span v-if="row.decided_by">· 管理员 #{{ row.decided_by }}</span>
            </div>
            <div class="decision-reason">{{ row.decision_reason ?? '—' }}</div>
          </template>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="200" fixed="right">
        <template #default="{ row }: { row: PrivacyRequest }">
          <template v-if="row.status === 'pending'">
            <el-button link type="success" @click="openDecision(row, 'approved')">通过</el-button>
            <el-button link type="danger" @click="openDecision(row, 'rejected')">驳回</el-button>
          </template>
          <router-link
            :to="{ name: 'consultation-detail', params: { id: row.consultation_id } }"
            class="link action-link"
          >
            查看咨询
          </router-link>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      class="pager"
      layout="total, prev, pager, next, sizes"
      :total="total"
      :current-page="query.page"
      :page-size="query.page_size"
      :page-sizes="[10, 20, 50]"
      @current-change="pageChanged"
      @size-change="sizeChanged"
    />

    <el-dialog v-model="decisionForm.visible" :title="decisionTitle" width="680px">
      <el-alert
        v-if="decisionForm.error"
        :title="decisionForm.error"
        type="error"
        :closable="false"
        style="margin-bottom: 12px"
      />
      <el-alert
        :title="decisionHint"
        :type="decisionForm.status === 'approved' ? 'info' : 'warning'"
        :closable="false"
        style="margin-bottom: 12px"
      />
      <div v-if="decisionForm.request" class="decision-target">
        咨询：
        <router-link
          :to="{ name: 'consultation-detail', params: { id: decisionForm.request.consultation_id } }"
          class="link"
        >
          查看咨询 #{{ decisionForm.request.consultation_id }}
        </router-link>
        <span class="muted">
          ｜申请人：{{ decisionForm.request.requester_name ?? '—' }}（{{ roleLabel(decisionForm.request.requester_role) }}
          #{{ decisionForm.request.requester_id }}）
          ｜申请原因：{{ decisionForm.request.reason }}
        </span>
      </div>
      <el-form label-position="top">
        <el-form-item v-if="needsRedactedContent" label="遮挡后的公开版本正文（1-1000 字）" required>
          <el-alert
            v-if="decisionForm.publicTextError"
            :title="decisionForm.publicTextError"
            type="warning"
            :closable="false"
            style="margin-bottom: 8px"
          />
          <el-input
            v-model="decisionForm.redactedContent"
            type="textarea"
            :rows="6"
            maxlength="1000"
            show-word-limit
            :disabled="decisionForm.loadingPublicText"
            placeholder="请填写遮挡后的公开正文，最多 1000 字"
          />
          <div v-if="decisionForm.loadingPublicText" class="muted loading-tip">
            正在加载公开正文、阶段进展与最终答复…
          </div>
        </el-form-item>
        <template v-if="needsRedactedContent && !decisionForm.loadingPublicText">
          <el-form-item
            v-for="item in decisionForm.progressItems"
            :key="item.eventId"
            :label="`遮挡后的公开阶段进展 #${item.eventId}（1-2000 字）`"
          >
            <el-input
              v-model="item.text"
              type="textarea"
              :rows="3"
              maxlength="2000"
              show-word-limit
              placeholder="请填写遮挡后的公开阶段进展"
            />
          </el-form-item>
          <el-form-item v-if="decisionForm.hasFinalReply" label="遮挡后的最终答复（1-2000 字）">
            <el-input
              v-model="decisionForm.redactedFinalReply"
              type="textarea"
              :rows="4"
              maxlength="2000"
              show-word-limit
              placeholder="请填写遮挡后的最终答复"
            />
          </el-form-item>
          <p
            v-if="decisionForm.progressItems.length === 0 && !decisionForm.hasFinalReply"
            class="muted loading-tip"
          >
            该咨询暂无公开阶段进展或最终答复，仅需更新公开正文。
          </p>
        </template>
        <el-form-item
          :label="decisionForm.status === 'approved' ? '审批意见' : '驳回原因'"
          required
        >
          <el-input
            v-model="decisionForm.decisionReason"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="至少 4 个字"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="decisionForm.visible = false">取消</el-button>
        <el-button
          :type="decisionForm.status === 'approved' ? 'success' : 'danger'"
          :loading="decisionForm.submitting"
          :disabled="!decisionValid"
          @click="submitDecision"
        >
          {{ decisionForm.status === 'approved' ? '确认通过' : '确认驳回' }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.privacy-requests-panel {
  padding-top: 4px;
}

.notice {
  margin: 0 0 12px;
  line-height: 1.6;
}

.link {
  color: #409eff;
  text-decoration: none;
}

.action-link {
  margin-left: 8px;
  font-size: 14px;
}

.reason-text,
.decision-reason {
  white-space: pre-wrap;
  line-height: 1.6;
}

.decision-reason {
  margin-top: 4px;
  color: #606266;
  font-size: 12px;
}

.pager {
  margin-top: 12px;
  justify-content: flex-end;
}

.decision-target {
  margin-bottom: 12px;
  line-height: 1.7;
}

.applicant-name {
  line-height: 1.4;
}

.applicant-meta {
  margin-top: 2px;
  font-size: 12px;
}

.loading-tip {
  margin-top: 4px;
  font-size: 12px;
}
</style>
