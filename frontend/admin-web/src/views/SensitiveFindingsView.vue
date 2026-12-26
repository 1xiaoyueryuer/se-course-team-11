<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute } from 'vue-router'

import { toApiError } from '@/api/client'
import {
  ignoreSensitiveFinding,
  listSensitiveFindings,
  redactSensitiveFinding,
  restrictSensitiveFinding,
  updateSensitivePublicText,
} from '@/api/privacy'
import ImageRedactionView from '@/views/ImageRedactionView.vue'
import PrivacyRequestsView from '@/views/PrivacyRequestsView.vue'
import type { SensitiveFinding } from '@/types/api'
import { formatDateTime, REASON_MIN_LENGTH } from '@/utils/prompt'

const route = useRoute()

function tabFromQuery(): string {
  const tab = route.query.tab
  return tab === 'image' || tab === 'privacy' ? tab : 'text'
}

const activeTab = ref(tabFromQuery())
watch(
  () => route.query.tab,
  () => {
    activeTab.value = tabFromQuery()
  },
)

const STATUS_LABELS: Record<string, string> = {
  pending: '待确认',
  resolved: '已处理',
  ignored: '已忽略',
  superseded: '已失效',
}

const ACTION_LABELS: Record<string, string> = {
  redact: '确认打码',
  restrict: '转受限可见',
  ignore: '忽略',
}

const items = ref<SensitiveFinding[]>([])
const total = ref(0)
const loading = ref(false)
const query = reactive({ page: 1, page_size: 20, status: '' })

const detailVisible = ref(false)
const detail = ref<SensitiveFinding | null>(null)

const redactDialog = reactive({
  visible: false,
  finding: null as SensitiveFinding | null,
  content: '',
  reason: '',
  saving: false,
})

const reasonDialog = reactive({
  visible: false,
  mode: 'restrict' as 'restrict' | 'ignore',
  finding: null as SensitiveFinding | null,
  reason: '',
  saving: false,
})

const editDialog = reactive({
  visible: false,
  finding: null as SensitiveFinding | null,
  content: '',
  reason: '',
  saving: false,
})

async function load(): Promise<void> {
  loading.value = true
  try {
    const page = await listSensitiveFindings({
      page: query.page,
      page_size: query.page_size,
      status: query.status || undefined,
    })
    items.value = page.items
    total.value = page.total
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    loading.value = false
  }
}

function search(): void {
  query.page = 1
  void load()
}

function openDetail(row: SensitiveFinding): void {
  detail.value = row
  detailVisible.value = true
}

function openRedact(row: SensitiveFinding): void {
  redactDialog.finding = row
  redactDialog.content = row.suggested_redacted_text || row.public_text || row.original_text || ''
  redactDialog.reason = ''
  redactDialog.visible = true
  detailVisible.value = false
}

function openEdit(row: SensitiveFinding): void {
  editDialog.finding = row
  editDialog.content = row.public_text || ''
  editDialog.reason = ''
  editDialog.visible = true
  detailVisible.value = false
}

function openReason(row: SensitiveFinding, mode: 'restrict' | 'ignore'): void {
  reasonDialog.finding = row
  reasonDialog.mode = mode
  reasonDialog.reason = ''
  reasonDialog.visible = true
  detailVisible.value = false
}

async function submitRedact(): Promise<void> {
  if (!redactDialog.finding) return
  if (!redactDialog.content.trim()) {
    ElMessage.warning('请填写遮挡后的公开文本')
    return
  }
  if (redactDialog.reason.trim().length < REASON_MIN_LENGTH) {
    ElMessage.warning(`原因至少 ${REASON_MIN_LENGTH} 个字`)
    return
  }
  redactDialog.saving = true
  try {
    await redactSensitiveFinding(
      redactDialog.finding.id,
      redactDialog.content.trim(),
      redactDialog.reason.trim(),
    )
    ElMessage.success('已确认打码并更新公开版本')
    redactDialog.visible = false
    await load()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    redactDialog.saving = false
  }
}

async function submitEdit(): Promise<void> {
  if (!editDialog.finding) return
  if (!editDialog.content.trim()) {
    ElMessage.warning('请填写公开文本')
    return
  }
  if (editDialog.reason.trim().length < REASON_MIN_LENGTH) {
    ElMessage.warning(`原因至少 ${REASON_MIN_LENGTH} 个字`)
    return
  }
  editDialog.saving = true
  try {
    await updateSensitivePublicText(
      editDialog.finding.id,
      editDialog.content.trim(),
      editDialog.reason.trim(),
    )
    ElMessage.success('公开文本已更新')
    editDialog.visible = false
    await load()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    editDialog.saving = false
  }
}

async function submitReason(): Promise<void> {
  if (!reasonDialog.finding) return
  if (reasonDialog.reason.trim().length < REASON_MIN_LENGTH) {
    ElMessage.warning(`原因至少 ${REASON_MIN_LENGTH} 个字`)
    return
  }
  reasonDialog.saving = true
  try {
    if (reasonDialog.mode === 'restrict') {
      await restrictSensitiveFinding(reasonDialog.finding.id, reasonDialog.reason.trim())
      ElMessage.success('已转为受限可见')
    } else {
      await ignoreSensitiveFinding(reasonDialog.finding.id, reasonDialog.reason.trim())
      ElMessage.success('已忽略该提示')
    }
    reasonDialog.visible = false
    await load()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    reasonDialog.saving = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-card">
    <h2>敏感信息提示</h2>
    <el-tabs v-model="activeTab">
      <el-tab-pane label="文字提示" name="text">
    <p class="muted notice">
      自动识别只生成待确认提示，不会自动修改公开内容，也不会拦截提交；必须由学校管理员人工确认并填写原因。
    </p>

    <div class="toolbar">
      <el-select v-model="query.status" style="width: 150px" @change="search">
        <el-option label="全部状态" value="" />
        <el-option label="待确认" value="pending" />
        <el-option label="已处理" value="resolved" />
        <el-option label="已忽略" value="ignored" />
        <el-option label="已失效" value="superseded" />
      </el-select>
      <span class="muted">共 {{ total }} 条提示</span>
      <div class="spacer" />
      <el-button @click="load">刷新</el-button>
    </div>

    <el-table v-loading="loading" :data="items" border stripe empty-text="暂无敏感信息提示">
      <el-table-column prop="id" label="ID" width="70" />
      <el-table-column label="咨询" min-width="200">
        <template #default="{ row }: { row: SensitiveFinding }">
          <strong>#{{ row.consultation_id }}</strong>
          <span v-if="row.consultation">
            {{ row.consultation.topic_name }} · {{ row.consultation.unit_name }}
          </span>
        </template>
      </el-table-column>
      <el-table-column prop="source_label" label="来源" width="100" />
      <el-table-column label="疑似敏感信息" min-width="250">
        <template #default="{ row }: { row: SensitiveFinding }">
          <div v-for="(match, index) in row.matches" :key="`${row.id}-${match.type}-${index}`" class="match-line">
            <el-tag size="small" type="danger">{{ match.label }}</el-tag>
            <span>{{ match.snippet }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }: { row: SensitiveFinding }">
          <el-tag :type="row.status === 'pending' ? 'warning' : 'info'">
            {{ STATUS_LABELS[row.status] ?? row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="创建时间" width="150">
        <template #default="{ row }: { row: SensitiveFinding }">
          {{ formatDateTime(row.created_at) }}
        </template>
      </el-table-column>
      <el-table-column label="操作" width="300">
        <template #default="{ row }: { row: SensitiveFinding }">
          <el-button link type="primary" @click="openDetail(row)">详情</el-button>
          <template v-if="row.status === 'pending'">
            <el-button link type="danger" @click="openRedact(row)">确认打码</el-button>
            <el-button link type="warning" @click="openReason(row, 'restrict')">转受限</el-button>
            <el-button link @click="openReason(row, 'ignore')">忽略</el-button>
          </template>
          <template v-else-if="row.status !== 'superseded'">
            <el-button link type="primary" @click="openEdit(row)">修改公开文本</el-button>
          </template>
          <span v-else class="muted">已失效</span>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      :current-page="query.page"
      :page-size="query.page_size"
      @current-change="
        (page: number) => {
          query.page = page
          void load()
        }
      "
    />
      </el-tab-pane>
      <el-tab-pane label="图片打码" name="image">
        <ImageRedactionView />
      </el-tab-pane>
      <el-tab-pane label="隐私申请" name="privacy">
        <PrivacyRequestsView />
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="detailVisible" title="敏感信息提示详情" width="720px">
      <template v-if="detail">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="咨询编号">#{{ detail.consultation_id }}</el-descriptions-item>
          <el-descriptions-item label="来源">
            {{ detail.source_label }}（版本 {{ detail.source_version }}）
          </el-descriptions-item>
          <el-descriptions-item label="主题">
            {{ detail.consultation?.topic_name ?? '—' }}
          </el-descriptions-item>
          <el-descriptions-item label="受理单位">
            {{ detail.consultation?.unit_name ?? '—' }}
          </el-descriptions-item>
          <el-descriptions-item label="状态">
            {{ STATUS_LABELS[detail.status] ?? detail.status }}
          </el-descriptions-item>
          <el-descriptions-item label="处理结果">
            {{ detail.resolution_action ? (ACTION_LABELS[detail.resolution_action] ?? detail.resolution_action) : '—' }}
          </el-descriptions-item>
        </el-descriptions>

        <h4>疑似命中</h4>
        <div class="match-list">
          <div v-for="match in detail.matches" :key="`${match.type}-${match.snippet}`" class="match-line">
            <el-tag type="danger">{{ match.label }}</el-tag>
            <span>{{ match.snippet }}</span>
          </div>
        </div>

        <h4>内部原文</h4>
        <pre class="text-box">{{ detail.original_text || '（无）' }}</pre>
        <h4>当前公开文本</h4>
        <pre class="text-box">{{ detail.public_text || '（无）' }}</pre>
        <p v-if="detail.resolution_reason" class="muted">
          处理原因：{{ detail.resolution_reason }} · {{ formatDateTime(detail.resolved_at) }}
        </p>
      </template>
      <template #footer>
        <template v-if="detail?.status === 'pending'">
          <el-button type="danger" @click="openRedact(detail)">确认打码</el-button>
          <el-button type="warning" @click="openReason(detail, 'restrict')">转受限可见</el-button>
          <el-button @click="openReason(detail, 'ignore')">忽略</el-button>
        </template>
        <el-button
          v-else-if="detail && detail.status !== 'superseded'"
          type="primary"
          @click="openEdit(detail)"
        >
          修改公开文本
        </el-button>
        <el-button @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="redactDialog.visible" title="确认打码" width="620px">
      <p class="muted">
        系统已按疑似片段生成打码建议文本，可直接修改；只替换当前公开版本，内部原文保持不变，并记录操作者、原因、前后值。
      </p>
      <el-form label-position="top">
        <el-form-item label="遮挡后的公开文本" required>
          <el-input v-model="redactDialog.content" type="textarea" :rows="5" maxlength="2000" show-word-limit />
        </el-form-item>
        <el-form-item label="原因" required>
          <el-input v-model="redactDialog.reason" placeholder="至少 4 个字" maxlength="200" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="redactDialog.visible = false">取消</el-button>
        <el-button type="danger" :loading="redactDialog.saving" @click="submitRedact">确认打码</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="editDialog.visible" title="修改当前公开文本" width="620px">
      <p class="muted">
        用于确认打码或忽略后再次调整公开文本；内部原文不变，并记录操作者、原因、前后值。
      </p>
      <el-form label-position="top">
        <el-form-item label="当前公开文本" required>
          <el-input v-model="editDialog.content" type="textarea" :rows="5" maxlength="2000" show-word-limit />
        </el-form-item>
        <el-form-item label="原因" required>
          <el-input v-model="editDialog.reason" placeholder="至少 4 个字" maxlength="200" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="editDialog.saving" @click="submitEdit">保存公开文本</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="reasonDialog.visible"
      :title="reasonDialog.mode === 'restrict' ? '转为受限可见' : '忽略敏感信息提示'"
      width="480px"
    >
      <p v-if="reasonDialog.mode === 'restrict'" class="muted">
        转为受限可见后，该咨询将从公开大厅移除，并发布公开版本变更事件。
      </p>
      <p v-else class="muted">忽略只记录原因，不修改任何公开内容或可见范围。</p>
      <el-form label-position="top">
        <el-form-item label="原因" required>
          <el-input v-model="reasonDialog.reason" placeholder="至少 4 个字" maxlength="200" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reasonDialog.visible = false">取消</el-button>
        <el-button
          :type="reasonDialog.mode === 'restrict' ? 'warning' : 'primary'"
          :loading="reasonDialog.saving"
          @click="submitReason"
        >
          确定
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.notice {
  margin: 0 0 12px;
  line-height: 1.6;
}

.match-line {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  font-size: 13px;
}

.match-list {
  margin-bottom: 12px;
}

h4 {
  margin: 14px 0 6px;
}

.text-box {
  margin: 0;
  padding: 10px 12px;
  max-height: 180px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
  background: #f5f7fa;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.6;
}

.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
