<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { decideFaqNomination, listFaqNominations } from '@/api/consultations'
import { listUnits } from '@/api/directory'
import { listAllStaff } from '@/api/users'
import type { AdminUser, Unit } from '@/types/api'
import type { FaqNomination, FaqNominationStatus } from '@/types/consultation'
import { REASON_MIN_LENGTH, formatDateTime } from '@/utils/prompt'

const router = useRouter()

const STATUS_LABELS: Record<FaqNominationStatus, string> = {
  pending: '待审批',
  approved: '已同意',
  rejected: '已拒绝',
}

const query = reactive({
  status: 'pending' as FaqNominationStatus | '',
  page: 1,
  page_size: 20,
})

const items = ref<FaqNomination[]>([])
const total = ref(0)
const loading = ref(false)
const errorMessage = ref('')
const units = ref<Unit[]>([])
const staff = ref<AdminUser[]>([])

onMounted(async () => {
  await Promise.all([loadPage(), loadUnits(), loadStaff()])
})

async function loadPage(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await listFaqNominations({
      status: query.status,
      page: query.page,
      page_size: query.page_size,
    })
    items.value = result.items
    total.value = result.total
  } catch (error) {
    errorMessage.value = toApiError(error).message
  } finally {
    loading.value = false
  }
}

async function loadUnits(): Promise<void> {
  try {
    const all: Unit[] = []
    let page = 1
    while (true) {
      const result = await listUnits({ page, page_size: 100, include_inactive: true })
      all.push(...result.items)
      if (all.length >= result.total || result.items.length === 0) break
      page += 1
    }
    units.value = all
  } catch (error) {
    ElMessage.warning(`单位名称加载失败：${toApiError(error).message}`)
  }
}

async function loadStaff(): Promise<void> {
  try {
    staff.value = await listAllStaff()
  } catch (error) {
    ElMessage.warning(`经办人员姓名加载失败：${toApiError(error).message}`)
  }
}

function unitName(unitId: number): string {
  return units.value.find((item) => item.id === unitId)?.name ?? `单位 #${unitId}`
}

function userName(userId: number | null): string {
  if (userId === null) return '—'
  const user = staff.value.find((item) => item.user_id === userId)
  return user ? `${user.display_name}（#${userId}）` : `#${userId}`
}

function statusLabel(status: string): string {
  return STATUS_LABELS[status as FaqNominationStatus] ?? status
}

function statusTag(status: string): 'warning' | 'success' | 'danger' | 'info' {
  if (status === 'pending') return 'warning'
  if (status === 'approved') return 'success'
  if (status === 'rejected') return 'danger'
  return 'info'
}

function search(): void {
  query.page = 1
  void loadPage()
}

function pageChanged(page: number): void {
  query.page = page
  void loadPage()
}

function sizeChanged(size: number): void {
  query.page_size = size
  query.page = 1
  void loadPage()
}

// ---------------------------------------------------------------- 审批

const decisionForm = reactive({
  visible: false,
  nominationId: 0,
  consultationId: 0,
  status: 'approved' as 'approved' | 'rejected',
  reason: '',
  submitting: false,
  error: '',
})

const decisionTitle = computed(() =>
  decisionForm.status === 'approved' ? '同意标记为常见问题' : '拒绝常见问题申请',
)

const decisionValid = computed(() => {
  const length = decisionForm.reason.trim().length
  return length >= REASON_MIN_LENGTH && length <= 200
})

function openDecision(nomination: FaqNomination, status: 'approved' | 'rejected'): void {
  Object.assign(decisionForm, {
    visible: true,
    nominationId: nomination.id,
    consultationId: nomination.consultation_id,
    status,
    reason: '',
    submitting: false,
    error: '',
  })
}

async function submitDecision(): Promise<void> {
  if (!decisionValid.value || decisionForm.submitting) return
  decisionForm.submitting = true
  decisionForm.error = ''
  try {
    await decideFaqNomination(decisionForm.nominationId, {
      status: decisionForm.status,
      decision_reason: decisionForm.reason.trim(),
    })
    decisionForm.visible = false
    ElMessage.success(
      decisionForm.status === 'approved'
        ? '已同意，该咨询将出现在公开大厅常见问题列表'
        : '已拒绝该常见问题申请',
    )
    await loadPage()
  } catch (error) {
    const apiError = toApiError(error)
    const fields = Object.values(apiError.fieldErrors)
    decisionForm.error = fields.length ? `${apiError.message}：${fields.join('；')}` : apiError.message
    if (apiError.status === 409) await loadPage()
  } finally {
    decisionForm.submitting = false
  }
}
</script>

<template>
  <div class="page-card">
    <div class="heading">
      <div>
        <h2>常见问题审批</h2>
        <p class="muted">审核单位提交的常见问题标记申请。同意前请先查看咨询原文与公开答复；审批结果与理由会保留，已决定的申请不可重复审批。</p>
      </div>
      <el-button @click="loadPage">刷新</el-button>
    </div>

    <div class="toolbar">
      <el-radio-group v-model="query.status" aria-label="按审批状态筛选" @change="search">
        <el-radio-button value="pending">待审批</el-radio-button>
        <el-radio-button value="approved">已同意</el-radio-button>
        <el-radio-button value="rejected">已拒绝</el-radio-button>
        <el-radio-button value="">全部</el-radio-button>
      </el-radio-group>
      <div class="spacer" />
      <span class="muted">共 {{ total }} 条</span>
    </div>

    <el-alert v-if="errorMessage" :title="errorMessage" type="error" :closable="false" style="margin-bottom: 12px" />

    <el-table v-loading="loading" :data="items" border stripe :empty-text="query.status === 'pending' ? '暂无待审批的常见问题申请' : '暂无常见问题申请'">
      <el-table-column label="申请编号" width="84">
        <template #default="{ row }: { row: FaqNomination }">#{{ row.id }}</template>
      </el-table-column>
      <el-table-column label="关联咨询" width="104">
        <template #default="{ row }: { row: FaqNomination }">
          <router-link :to="{ name: 'consultation-detail', params: { id: row.consultation_id } }" class="link">
            咨询 #{{ row.consultation_id }}
          </router-link>
        </template>
      </el-table-column>
      <el-table-column label="申请单位" min-width="120">
        <template #default="{ row }: { row: FaqNomination }">{{ unitName(row.unit_id) }}</template>
      </el-table-column>
      <el-table-column label="申请人" width="142">
        <template #default="{ row }: { row: FaqNomination }">{{ userName(row.proposer_id) }}</template>
      </el-table-column>
      <el-table-column label="申请原因" min-width="200">
        <template #default="{ row }: { row: FaqNomination }">
          <div class="reason-text">{{ row.reason }}</div>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="88">
        <template #default="{ row }: { row: FaqNomination }">
          <el-tag :type="statusTag(row.status)">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="申请时间" width="140">
        <template #default="{ row }: { row: FaqNomination }">{{ formatDateTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="审批结果" min-width="190">
        <template #default="{ row }: { row: FaqNomination }">
          <template v-if="row.status === 'pending'"><span class="muted">尚未审批</span></template>
          <template v-else>
            <div>{{ userName(row.decided_by) }}｜{{ formatDateTime(row.decided_at) }}</div>
            <div class="decision-reason">{{ row.decision_reason ?? '—' }}</div>
          </template>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="190" fixed="right">
        <template #default="{ row }: { row: FaqNomination }">
          <el-button
            v-if="row.status === 'pending'"
            link
            type="success"
            @click="openDecision(row, 'approved')"
          >
            同意
          </el-button>
          <el-button
            v-if="row.status === 'pending'"
            link
            type="danger"
            @click="openDecision(row, 'rejected')"
          >
            拒绝
          </el-button>
          <el-button
            link
            type="primary"
            @click="router.push({ name: 'consultation-detail', params: { id: row.consultation_id } })"
          >
            查看咨询详情
          </el-button>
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
      <el-alert v-if="decisionForm.error" :title="decisionForm.error" type="error" :closable="false" style="margin-bottom: 12px" />
      <el-alert
        v-if="decisionForm.status === 'approved'"
        :title="`同意后，咨询 #${decisionForm.consultationId} 会出现在公开大厅的常见问题列表；请确认其公开正文与答复适合作为常见问题复用。`"
        type="info"
        :closable="false"
        style="margin-bottom: 12px"
      />
      <el-alert
        v-else
        title="拒绝后不会进入公开大厅常见问题列表；审批理由会保留在申请记录中。"
        type="warning"
        :closable="false"
        style="margin-bottom: 12px"
      />
      <div class="decision-target">
        咨询：
        <router-link :to="{ name: 'consultation-detail', params: { id: decisionForm.consultationId } }" class="link">
          查看咨询 #{{ decisionForm.consultationId }} 的原文与公开答复
        </router-link>
      </div>
      <el-form label-position="top">
        <el-form-item :label="decisionForm.status === 'approved' ? '同意理由' : '拒绝理由'" required>
          <el-input
            v-model="decisionForm.reason"
            type="textarea"
            :rows="4"
            maxlength="200"
            show-word-limit
            :placeholder="decisionForm.status === 'approved' ? '至少 4 个字，如：内容具有共性，公开答复完整，可复用为常见问题' : '至少 4 个字，如：个案特征明显，涉及未公开处理细节，不列为常见问题'"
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
          {{ decisionForm.status === 'approved' ? '确认同意' : '确认拒绝' }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.heading h2 {
  margin: 0 0 6px;
}

.heading p {
  margin: 0 0 12px;
  line-height: 1.7;
}

.link {
  color: #1d4ed8;
  text-decoration: none;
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

@media (max-width: 768px) {
  .heading {
    flex-wrap: wrap;
  }

  .heading h2 {
    font-size: 20px;
  }

  .reason-text,
  .decision-reason {
    overflow-wrap: anywhere;
  }
}
</style>
