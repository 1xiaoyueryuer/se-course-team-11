<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { fetchMyConsultations } from '@/api/consultation'
import { useMessageStore } from '@/stores/messages'
import type { ConsultationStatus, ConsultationSummary, Page } from '@/types/api'

const STATUS_LABELS: Record<string, string> = {
  '': '全部',
  pending: '待受理',
  processing: '办理中',
  closed: '已办结',
  cancelled: '已取消',
}

const STATUS_OPTIONS: Array<{ value: '' | ConsultationStatus; label: string }> = [
  { value: '', label: STATUS_LABELS[''] },
  { value: 'pending', label: STATUS_LABELS.pending },
  { value: 'processing', label: STATUS_LABELS.processing },
  { value: 'closed', label: STATUS_LABELS.closed },
  { value: 'cancelled', label: STATUS_LABELS.cancelled },
]

const TYPES: Record<string, string> = {
  consultation: '事务咨询',
  suggestion: '意见建议',
  complaint: '投诉举报',
  repair: '报修建议',
}

const list = ref<ConsultationSummary[]>([])
const messageStore = useMessageStore()
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const status = ref('')
const keyword = ref('')
const loading = ref(false)

onMounted(async () => {
  await Promise.all([loadPage(), messageStore.refreshUnread()])
})

async function loadPage(): Promise<void> {
  loading.value = true
  try {
    const result: Page<ConsultationSummary> = await fetchMyConsultations({
      page: page.value,
      page_size: pageSize.value,
      status: status.value || undefined,
      keyword: keyword.value || undefined,
    })
    list.value = result.items
    total.value = result.total
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    loading.value = false
  }
}

function search(): void {
  page.value = 1
  void loadPage()
}

function pageChanged(): void {
  void loadPage()
}

function statusTag(s: ConsultationStatus): 'info' | 'warning' | 'success' | 'danger' | '' {
  if (s === 'pending') return 'warning'
  if (s === 'processing' || s === 'supervising') return ''
  if (s === 'closed') return 'success'
  return 'info'
}

function formatDateTimeToSeconds(value: string): string {
  return value.slice(0, 19).replace('T', ' ')
}
</script>

<template>
  <div class="page-card">
    <h2>我的咨询</h2>
    <el-alert
      v-if="messageStore.unread > 0"
      type="success"
      :closable="false"
      show-icon
      style="margin-bottom: 12px"
    >
      <template #title>
        你有 {{ messageStore.unread }} 条未读的办结通知，
        <router-link :to="{ name: 'messages' }">前往消息中心查看</router-link>
      </template>
    </el-alert>
    <div class="toolbar">
      <el-select v-model="status" style="width: 140px" @change="search">
        <el-option
          v-for="option in STATUS_OPTIONS"
          :key="option.value"
          :label="option.label"
          :value="option.value"
        />
      </el-select>
      <el-input
        v-model="keyword"
        placeholder="搜索正文关键词"
        style="width: 240px"
        clearable
        @keyup.enter="search"
        @clear="search"
      />
      <el-button @click="search">搜索</el-button>
    </div>

    <el-table v-loading="loading" :data="list" style="width: 100%">
      <el-table-column label="#" width="60">
        <template #default="{ row }: { row: ConsultationSummary }">
          <router-link :to="{ name: 'mine-detail', params: { id: row.id } }" class="detail-link">
            {{ row.id }}
          </router-link>
        </template>
      </el-table-column>
      <el-table-column label="类型" width="100">
        <template #default="{ row }: { row: ConsultationSummary }">
          {{ TYPES[row.type] ?? row.type }}
        </template>
      </el-table-column>
      <el-table-column label="摘要" min-width="200">
        <template #default="{ row }: { row: ConsultationSummary }">
          {{ row.summary }}
        </template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }: { row: ConsultationSummary }">
          <el-tag :type="statusTag(row.student_status)">
            {{ STATUS_LABELS[row.student_status] ?? row.student_status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="受理单位" width="160">
        <template #default="{ row }: { row: ConsultationSummary }">
          {{ row.unit_name }}
        </template>
      </el-table-column>
      <el-table-column label="主题" width="120">
        <template #default="{ row }: { row: ConsultationSummary }">
          {{ row.topic_name }}
        </template>
      </el-table-column>
      <el-table-column label="公开范围" width="100">
        <template #default="{ row }: { row: ConsultationSummary }">
          {{ row.visibility === 'public' ? '公开' : '受限' }}
        </template>
      </el-table-column>
      <el-table-column label="提交时间" width="170">
        <template #default="{ row }: { row: ConsultationSummary }">
          {{ formatDateTimeToSeconds(row.created_at) }}
        </template>
      </el-table-column>
      <el-table-column label="操作" width="100" fixed="right">
        <template #default="{ row }: { row: ConsultationSummary }">
          <router-link :to="{ name: 'mine-detail', params: { id: row.id } }" class="detail-link">
            查看详情
          </router-link>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      v-if="total > pageSize"
      style="margin-top: 12px; justify-content: flex-end"
      layout="prev, pager, next"
      :total="total"
      :page-size="pageSize"
      :current-page="page"
      @current-change="(p: number) => { page = p; pageChanged() }"
    />
  </div>
</template>

<style scoped>
.detail-link {
  color: #409eff;
  text-decoration: none;
}

.detail-link:hover {
  text-decoration: underline;
}
</style>
