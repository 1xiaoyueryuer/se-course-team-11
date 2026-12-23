<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { listDirectoryAudits } from '@/api/directory'
import type { DirectoryAudit } from '@/types/api'
import { formatDateTime } from '@/utils/prompt'

const audits = ref<DirectoryAudit[]>([])
const total = ref(0)
const loading = ref(false)

const query = reactive({ page: 1, page_size: 20, entity_type: '', entity_id: '' })

const ENTITY_LABELS: Record<string, string> = {
  unit: '单位',
  topic: '主题',
  topic_unit: '主题关联',
  calendar: '工作日历',
  deadline: '答复时限',
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const page = await listDirectoryAudits({
      page: query.page,
      page_size: query.page_size,
      entity_type: query.entity_type || undefined,
      entity_id: query.entity_id ? Number(query.entity_id) : undefined,
    })
    audits.value = page.items
    total.value = page.total
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-card">
    <div class="toolbar">
      <el-select v-model="query.entity_type" placeholder="全部对象" clearable style="width: 160px">
        <el-option label="单位" value="unit" />
        <el-option label="主题" value="topic" />
        <el-option label="主题关联" value="topic_unit" />
        <el-option label="工作日历" value="calendar" />
        <el-option label="答复时限" value="deadline" />
      </el-select>
      <el-input v-model="query.entity_id" placeholder="对象 ID" style="width: 140px" clearable />
      <el-button type="primary" @click="load">查询</el-button>
      <span class="muted">管理员对目录的每次变更都留原因、前后值与 request_id。</span>
    </div>

    <el-table v-loading="loading" :data="audits" border stripe>
      <el-table-column label="时间" width="150">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="对象" width="110">
        <template #default="{ row }">{{ ENTITY_LABELS[row.entity_type] ?? row.entity_type }}</template>
      </el-table-column>
      <el-table-column prop="entity_id" label="对象 ID" width="100" />
      <el-table-column prop="action" label="动作" width="100" />
      <el-table-column prop="reason" label="原因" min-width="180" />
      <el-table-column prop="actor_user_id" label="操作者" width="100" />
      <el-table-column label="变更前" min-width="200">
        <template #default="{ row }">
          <span class="muted">{{ row.before_value ? JSON.stringify(row.before_value) : '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="变更后" min-width="200">
        <template #default="{ row }">
          <span class="muted">{{ row.after_value ? JSON.stringify(row.after_value) : '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="request_id" label="request_id" min-width="180" />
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
  </div>
</template>

<style scoped>
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
