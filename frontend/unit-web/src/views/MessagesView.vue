<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { listMessages, markMessageRead } from '@/api/messages'
import { useAuthStore } from '@/stores/auth'
import { useMessageStore } from '@/stores/messages'
import type { MessageItem, MessageType } from '@/types/messages'

const router = useRouter()
const auth = useAuthStore()
const messageStore = useMessageStore()

const TYPE_LABELS: Record<MessageType, string> = {
  consultation_closed: '办结通知',
  supervision_timeout: '超时督办',
  privacy_decided: '隐私审批',
}

const items = ref<MessageItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const messageType = ref('')
const unreadOnly = ref(false)
const loading = ref(false)
const readingId = ref<number | null>(null)

const typeOptions = computed(() => {
  const options = [{ label: '全部类型', value: '' }]
  if (auth.user?.role === 'student') {
    options.push({ label: '办结通知', value: 'consultation_closed' })
  } else {
    options.push({ label: '超时督办', value: 'supervision_timeout' })
  }
  options.push({ label: '隐私审批', value: 'privacy_decided' })
  return options
})

const canOpenConsultation = computed(() => auth.user?.role === 'student' || auth.user?.role === 'staff')

onMounted(async () => {
  await Promise.all([loadPage(), messageStore.refreshUnread()])
})

async function loadPage(): Promise<void> {
  loading.value = true
  try {
    const result = await listMessages({
      page: page.value,
      page_size: pageSize,
      type: messageType.value || undefined,
      unread: unreadOnly.value ? true : undefined,
    })
    items.value = result.items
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

async function markRead(item: MessageItem): Promise<void> {
  readingId.value = item.id
  try {
    const result = await markMessageRead(item.id)
    item.read_at = result.read_at
    item.is_read = true
    await messageStore.refreshUnread()
    if (unreadOnly.value) await loadPage()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    readingId.value = null
  }
}

function openConsultation(item: MessageItem): void {
  if (item.consultation_id === null) return
  if (auth.user?.role === 'student') {
    void router.push({ name: 'mine-detail', params: { id: item.consultation_id } })
  } else if (auth.user?.role === 'staff') {
    void router.push({ name: 'workbench-detail', params: { id: item.consultation_id } })
  }
}

function formatTime(value: string): string {
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <div class="page-card">
    <h2>消息中心</h2>
    <div class="toolbar">
      <el-select v-model="messageType" aria-label="按消息类型筛选" style="width: 150px" @change="search">
        <el-option v-for="option in typeOptions" :key="option.value" :label="option.label" :value="option.value" />
      </el-select>
      <el-checkbox v-model="unreadOnly" @change="search">只看未读</el-checkbox>
      <div class="spacer" />
      <el-button @click="search">刷新</el-button>
    </div>

    <el-table v-loading="loading" :data="items" style="width: 100%" empty-text="暂无消息">
      <el-table-column label="状态" width="80">
        <template #default="{ row }: { row: MessageItem }">
          <el-tag :type="row.is_read ? 'info' : 'danger'">{{ row.is_read ? '已读' : '未读' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="类型" width="110">
        <template #default="{ row }: { row: MessageItem }">{{ TYPE_LABELS[row.type] ?? row.type }}</template>
      </el-table-column>
      <el-table-column label="标题" width="150">
        <template #default="{ row }: { row: MessageItem }">{{ row.title }}</template>
      </el-table-column>
      <el-table-column label="内容" min-width="280">
        <template #default="{ row }: { row: MessageItem }">{{ row.body }}</template>
      </el-table-column>
      <el-table-column label="时间" width="175">
        <template #default="{ row }: { row: MessageItem }">{{ formatTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="160">
        <template #default="{ row }: { row: MessageItem }">
          <el-button
            v-if="!row.is_read"
            link
            type="primary"
            :loading="readingId === row.id"
            @click="markRead(row)"
          >
            标记已读
          </el-button>
          <el-button
            v-if="canOpenConsultation && row.consultation_id !== null"
            link
            type="primary"
            @click="openConsultation(row)"
          >
            查看咨询
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      v-if="total > pageSize"
      style="margin-top: 12px; justify-content: flex-end"
      layout="total, prev, pager, next"
      :total="total"
      :page-size="pageSize"
      :current-page="page"
      @current-change="(value: number) => { page = value; void loadPage() }"
    />
  </div>
</template>
