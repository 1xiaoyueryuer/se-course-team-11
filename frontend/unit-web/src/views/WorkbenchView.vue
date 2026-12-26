<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { toApiError } from '@/api/client'
import { fetchUnitConsultations } from '@/api/consultation'
import type { ConsultationStatus, UnitConsultationSummary, Page } from '@/types/api'

const STATUS_LABELS: Record<ConsultationStatus | '', string> = {
  '': '全部', pending: '待受理', processing: '办理中', supervising: '督办中', closed: '已办结', cancelled: '已取消',
}
const TYPES: Record<string, string> = {
  consultation: '事务咨询', suggestion: '意见建议', complaint: '投诉举报', repair: '报修建议',
}

const list = ref<UnitConsultationSummary[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const status = ref('')
const keyword = ref('')
const mine = ref(false)
const loading = ref(false)

onMounted(async () => { await loadPage() })

async function loadPage(): Promise<void> {
  loading.value = true
  try {
    const result: Page<UnitConsultationSummary> = await fetchUnitConsultations({
      page: page.value, page_size: pageSize.value,
      status: status.value || undefined,
      keyword: keyword.value || undefined,
      mine: mine.value || undefined,
    })
    list.value = result.items
    total.value = result.total
  } catch (error) { ElMessage.error(toApiError(error).message) } finally { loading.value = false }
}

function search(): void { page.value = 1; void loadPage() }
function pageChanged(): void { void loadPage() }
function statusTag(s: ConsultationStatus): 'info' | 'warning' | 'success' | 'danger' | 'primary' {
  if (s === 'pending') return 'warning'; if (s === 'supervising') return 'danger'; if (s === 'closed') return 'success'; if (s === 'cancelled') return 'info'; return 'primary'
}
</script>

<template>
  <div class="page-card">
    <h2>本单位咨询</h2>
    <div class="toolbar">
      <el-select v-model="status" aria-label="按状态筛选" style="width: 140px" @change="search">
        <el-option v-for="(label, key) in STATUS_LABELS" :key="key" :label="label" :value="key" />
      </el-select>
      <el-input v-model="keyword" aria-label="搜索正文或主题" placeholder="搜索正文或主题" style="width: 240px" clearable @keyup.enter="search" @clear="search" />
      <el-checkbox v-model="mine" @change="search">仅看我的</el-checkbox>
      <div class="spacer" />
      <el-button @click="search">搜索</el-button>
    </div>

    <el-table v-loading="loading" :data="list" style="width: 100%">
      <el-table-column label="#" width="60">
        <template #default="{ row }: { row: UnitConsultationSummary }">
          <router-link :to="{ name: 'workbench-detail', params: { id: row.id } }" class="detail-link">
            {{ row.id }}
          </router-link>
        </template>
      </el-table-column>
      <el-table-column label="类型" width="100">
        <template #default="{ row }">{{ TYPES[row.type] ?? row.type }}</template>
      </el-table-column>
      <el-table-column label="摘要" min-width="200">
        <template #default="{ row }">{{ row.summary }}</template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }: { row: UnitConsultationSummary }">
          <el-tag :type="statusTag(row.status)">{{ (STATUS_LABELS as Record<string, string>)[row.status] ?? row.status }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="已认领" width="80">
        <template #default="{ row }">{{ row.claimed ? '是' : '否' }}</template>
      </el-table-column>
      <el-table-column label="主题" width="120">
        <template #default="{ row }">{{ row.topic_name }}</template>
      </el-table-column>
      <el-table-column label="公开" width="70">
        <template #default="{ row }">{{ row.visibility === 'public' ? '公开' : '受限' }}</template>
      </el-table-column>
      <el-table-column label="阶段截止" width="110">
        <template #default="{ row }">{{ row.stage_due_at ? row.stage_due_at.slice(0, 10) : '-' }}</template>
      </el-table-column>
      <el-table-column label="提交时间" width="170">
        <template #default="{ row }">{{ row.created_at }}</template>
      </el-table-column>
      <el-table-column label="操作" width="100" fixed="right">
        <template #default="{ row }: { row: UnitConsultationSummary }">
          <router-link :to="{ name: 'workbench-detail', params: { id: row.id } }" class="detail-link">
            查看详情
          </router-link>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      v-if="total > pageSize" style="margin-top: 12px; justify-content: flex-end"
      layout="prev, pager, next" :total="total" :page-size="pageSize"
      :current-page="page" @current-change="(p: number) => { page = p; pageChanged() }"
    />
  </div>
</template>

<style scoped>
.detail-link {
  color: #1d4ed8;
  text-decoration: none;
}

.detail-link:hover {
  text-decoration: underline;
}
</style>
