<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { listAdminConsultations } from '@/api/consultations'
import { listUnits } from '@/api/directory'
import { listAllStaff } from '@/api/users'
import type { AdminUser, Unit } from '@/types/api'
import type { AdminConsultationSummary, ConsultationStatus } from '@/types/consultation'
import { formatDateTime } from '@/utils/prompt'

const router = useRouter()

const STATUS_LABELS: Record<ConsultationStatus, string> = {
  pending: '待受理',
  processing: '处理中',
  supervising: '督办中',
  closed: '已办结',
  cancelled: '已取消',
}

const TYPE_LABELS: Record<string, string> = {
  consultation: '事务咨询',
  suggestion: '意见建议',
  complaint: '投诉举报',
  repair: '报修建议',
}

const STATUS_OPTIONS = [
  { label: '全部状态', value: '' },
  { label: '待受理', value: 'pending' },
  { label: '处理中', value: 'processing' },
  { label: '督办中', value: 'supervising' },
  { label: '已办结', value: 'closed' },
  { label: '已取消', value: 'cancelled' },
]

const query = reactive({
  page: 1,
  page_size: 20,
  status: '',
  unitId: null as number | null,
  unclaimed: false,
})

const items = ref<AdminConsultationSummary[]>([])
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
    const result = await listAdminConsultations({
      page: query.page,
      page_size: query.page_size,
      status: query.status || undefined,
      unit_id: query.unitId ?? undefined,
      unclaimed: query.unclaimed || undefined,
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
    ElMessage.warning(`单位筛选项加载失败：${toApiError(error).message}`)
  }
}

async function loadStaff(): Promise<void> {
  try {
    staff.value = await listAllStaff()
  } catch (error) {
    ElMessage.warning(`经办人员姓名加载失败：${toApiError(error).message}`)
  }
}

function staffName(userId: number | null): string {
  if (userId === null) return '未认领'
  const user = staff.value.find((item) => item.user_id === userId)
  return user ? `${user.display_name}（#${userId}）` : `#${userId}`
}

function statusTag(status: ConsultationStatus): 'info' | 'warning' | 'success' | 'danger' | 'primary' {
  if (status === 'pending') return 'warning'
  if (status === 'supervising') return 'danger'
  if (status === 'closed') return 'success'
  if (status === 'cancelled') return 'info'
  return 'primary'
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
</script>

<template>
  <div class="page-card">
    <div class="heading">
      <div>
        <h2>咨询处置</h2>
        <p class="muted">查看全部咨询完整原文，按需分派、改派、直接处置或作废；所有管理动作均需填写原因。</p>
      </div>
      <el-button @click="loadPage">刷新</el-button>
    </div>

    <div class="toolbar">
      <el-select v-model="query.status" aria-label="按状态筛选" placeholder="全部状态" style="width: 150px" @change="search">
        <el-option v-for="option in STATUS_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
      </el-select>
      <el-select
        v-model="query.unitId"
        aria-label="按目标单位筛选"
        clearable
        filterable
        placeholder="全部目标单位"
        style="width: 230px"
        @change="search"
      >
        <el-option
          v-for="unit in units"
          :key="unit.id"
          :label="unit.is_active ? unit.name : `${unit.name}（已停用）`"
          :value="unit.id"
        />
      </el-select>
      <el-checkbox v-model="query.unclaimed" @change="search">只看未认领</el-checkbox>
      <div class="spacer" />
      <el-button type="primary" @click="search">查询</el-button>
    </div>

    <el-alert v-if="errorMessage" :title="errorMessage" type="error" :closable="false" style="margin-bottom: 12px" />

    <el-table v-loading="loading" :data="items" border stripe empty-text="暂无符合条件的咨询">
      <el-table-column label="编号" width="84">
        <template #default="{ row }: { row: AdminConsultationSummary }">
          <router-link :to="{ name: 'consultation-detail', params: { id: row.id } }" class="link">
            #{{ row.id }}
          </router-link>
        </template>
      </el-table-column>
      <el-table-column label="类型" width="104">
        <template #default="{ row }: { row: AdminConsultationSummary }">
          {{ TYPE_LABELS[row.type] ?? row.type }}
        </template>
      </el-table-column>
      <el-table-column prop="topic_name" label="主题" min-width="130" />
      <el-table-column label="摘要" min-width="230">
        <template #default="{ row }: { row: AdminConsultationSummary }">
          <router-link :to="{ name: 'consultation-detail', params: { id: row.id } }" class="summary-link">
            {{ row.summary }}
          </router-link>
        </template>
      </el-table-column>
      <el-table-column prop="unit_name" label="目标单位" min-width="150" />
      <el-table-column label="当前经办人" min-width="170">
        <template #default="{ row }: { row: AdminConsultationSummary }">
          {{ staffName(row.claimed_by) }}
        </template>
      </el-table-column>
      <el-table-column label="状态" width="96">
        <template #default="{ row }: { row: AdminConsultationSummary }">
          <el-tag :type="statusTag(row.status)">{{ STATUS_LABELS[row.status] ?? row.status }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="公开范围" width="90">
        <template #default="{ row }: { row: AdminConsultationSummary }">
          {{ row.visibility === 'public' ? '公开' : '受限' }}
        </template>
      </el-table-column>
      <el-table-column label="提交时间" width="160">
        <template #default="{ row }: { row: AdminConsultationSummary }">
          {{ formatDateTime(row.created_at) }}
        </template>
      </el-table-column>
      <el-table-column label="操作" width="110" fixed="right">
        <template #default="{ row }: { row: AdminConsultationSummary }">
          <el-button
            link
            type="primary"
            @click="router.push({ name: 'consultation-detail', params: { id: row.id } })"
          >
            查看处置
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
}

.link,
.summary-link {
  color: #1d4ed8;
  text-decoration: none;
}

.summary-link {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.pager {
  margin-top: 12px;
  justify-content: flex-end;
}

@media (max-width: 768px) {
  .heading {
    flex-wrap: wrap;
  }

  .heading h2 {
    font-size: 20px;
  }

  .summary-link {
    overflow-wrap: anywhere;
  }
}
</style>
