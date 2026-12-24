<script setup lang="ts">
/** 来源浏览：导入语料的只读列表与详情（登录后可见）。 */

import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import * as aiApi from '@/api/ai'
import { toApiError } from '@/api/client'
import type { ImportedConsultation, ImportedDetail } from '@/types/api'

const items = ref<ImportedConsultation[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const keyword = ref('')

const detail = ref<ImportedDetail | null>(null)
const detailVisible = ref(false)

async function load() {
  loading.value = true
  try {
    const result = await aiApi.listSources(page.value, pageSize, {
      keyword: keyword.value || undefined,
    })
    items.value = result.items
    total.value = result.total
  } catch (e) {
    ElMessage.error(toApiError(e).message)
  } finally {
    loading.value = false
  }
}

async function openDetail(id: number) {
  try {
    detail.value = await aiApi.getSource(id)
    detailVisible.value = true
  } catch (e) {
    ElMessage.error(toApiError(e).message)
  }
}

onMounted(load)
</script>

<template>
  <div style="padding:20px;overflow-y:auto;height:100%;box-sizing:border-box">
    <div style="display:flex;align-items:center;gap:8px;margin-bottom:16px">
      <h2 style="margin:0">来源浏览</h2>
      <span class="muted">公开答复语料（课程内部快照，非实时，无后续更新）</span>
      <span style="flex:1"></span>
      <el-input v-model="keyword" placeholder="按提问内容搜索" style="width:240px" clearable @keyup.enter="page=1;load()" />
      <el-button @click="page=1;load()">查询</el-button>
    </div>

    <el-table :data="items" v-loading="loading" style="width:100%" @row-click="(row: ImportedConsultation) => openDetail(row.id)">
      <el-table-column prop="consultation_id" label="咨询ID" width="180" />
      <el-table-column prop="unit_name" label="受理单位" width="140" />
      <el-table-column prop="question" label="提问内容" min-width="280" show-overflow-tooltip />
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag :type="row.status === 'replied' || row.status === 'closed' ? 'success' : 'info'" size="small">
            {{ row.status === 'closed' ? '已评价' : row.status === 'replied' ? '已回复' : '已提交' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="时间" width="120">
        <template #default="{ row }">{{ row.asked_at ? row.asked_at.slice(0,10) : '' }}</template>
      </el-table-column>
      <el-table-column label="事件/图片" width="90">
        <template #default="{ row }">{{ row.event_count }} / {{ row.image_count }}</template>
      </el-table-column>
    </el-table>

    <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total"
                   layout="prev, pager, next, total" style="margin-top:16px" @current-change="load" />

    <!-- 详情 -->
    <el-dialog v-model="detailVisible" :title="detail?.unit_name || '详情'" width="720px">
      <div v-if="detail">
        <div class="muted">咨询ID：{{ detail.consultation_id }}</div>
        <el-divider content-position="left">时间线</el-divider>
        <div v-for="ev in detail.events" :key="ev.seq" style="margin-bottom:12px;padding:8px;background:#f5f7fa;border-radius:4px">
          <div style="display:flex;gap:8px;align-items:center">
            <el-tag size="small" :type="ev.status_code === 'replied' ? 'success' : ev.status_code === 'closed' ? 'warning' : 'info'">
              {{ ev.status_text }}
            </el-tag>
            <span class="muted">{{ ev.occurred_at ? ev.occurred_at.slice(0,19).replace('T',' ') : '' }}</span>
          </div>
          <div style="margin-top:4px;white-space:pre-wrap">{{ ev.content || '（无文本，含图片）' }}</div>
        </div>
        <div v-if="detail.source_url" style="margin-top:8px">
          <a :href="detail.source_url" target="_blank">查看原文</a>
        </div>
      </div>
    </el-dialog>
  </div>
</template>