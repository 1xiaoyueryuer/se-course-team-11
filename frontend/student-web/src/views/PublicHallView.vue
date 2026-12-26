<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { fetchPublicConsultations } from '@/api/public'
import type { Page, PublicConsultation } from '@/types/api'

const TYPES: Record<string, string> = {
  consultation: '事务咨询',
  suggestion: '意见建议',
  complaint: '投诉举报',
  repair: '报修建议',
}

const list = ref<PublicConsultation[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const tab = ref<'all' | 'faq'>('all')
const keyword = ref('')
const type = ref('')
const loading = ref(false)

onMounted(async () => {
  await loadPage()
})

async function loadPage(): Promise<void> {
  loading.value = true
  try {
    const result: Page<PublicConsultation> = await fetchPublicConsultations({
      page: page.value,
      page_size: pageSize.value,
      tab: tab.value,
      keyword: keyword.value || undefined,
      type: type.value || undefined,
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
</script>

<template>
  <div class="page-card">
    <h2>公开大厅</h2>
    <div class="toolbar">
      <el-radio-group v-model="tab" @change="search">
        <el-radio-button value="all">全部</el-radio-button>
        <el-radio-button value="faq">常见问题</el-radio-button>
      </el-radio-group>
      <el-select v-model="type" style="width: 140px" clearable @change="search">
        <el-option
          v-for="(label, key) in TYPES"
          :key="key"
          :label="label"
          :value="key"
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
        <template #default="{ row }: { row: PublicConsultation }">
          <router-link :to="{ name: 'public-detail', params: { id: row.id } }" class="detail-link">
            {{ row.id }}
          </router-link>
        </template>
      </el-table-column>
      <el-table-column label="类型" width="100">
        <template #default="{ row }: { row: PublicConsultation }">
          {{ TYPES[row.type] ?? row.type }}
        </template>
      </el-table-column>
      <el-table-column label="问题" min-width="240">
        <template #default="{ row }: { row: PublicConsultation }">
          <span v-if="row.faq">⭐</span> {{ row.question }}
        </template>
      </el-table-column>
      <el-table-column label="受理单位" width="160">
        <template #default="{ row }: { row: PublicConsultation }">
          {{ row.unit_name }}
        </template>
      </el-table-column>
      <el-table-column label="主题" width="120">
        <template #default="{ row }: { row: PublicConsultation }">
          {{ row.topic_name }}
        </template>
      </el-table-column>
      <el-table-column label="办结" width="110">
        <template #default="{ row }: { row: PublicConsultation }">
          {{ row.closed_at ? row.closed_at.slice(0, 10) : '-' }}
        </template>
      </el-table-column>
      <el-table-column label="打码" width="70">
        <template #default="{ row }: { row: PublicConsultation }">
          {{ row.redacted ? '是' : '否' }}
        </template>
      </el-table-column>
      <el-table-column label="操作" width="100" fixed="right">
        <template #default="{ row }: { row: PublicConsultation }">
          <router-link :to="{ name: 'public-detail', params: { id: row.id } }" class="detail-link">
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