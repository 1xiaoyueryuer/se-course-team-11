<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'

import { toApiError } from '@/api/client'
import { fetchPublicConsultation } from '@/api/public'
import SecureImage from '@/components/SecureImage.vue'
import type { PublicConsultation } from '@/types/api'

const route = useRoute()
const router = useRouter()
const id = Number(route.params.id)

const detail = ref<PublicConsultation | null>(null)
const loading = ref(false)

const TYPES: Record<string, string> = {
  consultation: '事务咨询',
  suggestion: '意见建议',
  complaint: '投诉举报',
  repair: '报修建议',
}

onMounted(async () => {
  loading.value = true
  try {
    detail.value = await fetchPublicConsultation(id)
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="page-card" style="max-width: 860px; margin: 0 auto" v-loading="loading">
    <template v-if="detail">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px">
        <h2>公开咨询 #{{ detail.id }}</h2>
        <div>
          <el-tag v-if="detail.faq" type="warning" style="margin-right: 8px">常见问题</el-tag>
          <el-tag v-if="detail.redacted" type="info">已打码</el-tag>
        </div>
      </div>

      <el-descriptions :column="2" border style="margin-bottom: 16px">
        <el-descriptions-item label="类型">{{ TYPES[detail.type] ?? detail.type }}</el-descriptions-item>
        <el-descriptions-item label="主题">{{ detail.topic_name }}</el-descriptions-item>
        <el-descriptions-item label="受理单位">{{ detail.unit_name }}</el-descriptions-item>
        <el-descriptions-item label="办结时间">{{ detail.closed_at ?? '-' }}</el-descriptions-item>
        <el-descriptions-item label="提问学生">{{ detail.author_name ?? '匿名' }}</el-descriptions-item>
      </el-descriptions>

      <el-card shadow="never" style="margin-bottom: 16px">
        <template #header>问题</template>
        <div style="white-space: pre-wrap">{{ detail.question }}</div>
      </el-card>

      <el-card v-if="detail.answer" shadow="never" style="margin-bottom: 16px">
        <template #header>正式答复</template>
        <div style="white-space: pre-wrap">{{ detail.answer }}</div>
      </el-card>

      <el-card v-if="detail.events.length" shadow="never" style="margin-bottom: 16px">
        <template #header>办理过程（公开）</template>
        <el-timeline>
          <el-timeline-item
            v-for="event in detail.events"
            :key="event.id"
            :timestamp="event.created_at"
            placement="top"
          >
            <div v-if="event.text" style="white-space: pre-wrap">{{ event.text }}</div>
            <div v-else-if="event.public_body" style="white-space: pre-wrap">{{ event.public_body }}</div>
            <span class="muted">— {{ event.event_type }}</span>
          </el-timeline-item>
        </el-timeline>
      </el-card>

      <el-card v-if="detail.evaluations.length" shadow="never" style="margin-bottom: 16px">
        <template #header>评价（公开）</template>
        <div v-for="ev in detail.evaluations" :key="ev.id" style="margin-bottom: 8px">
          <el-rate :model-value="ev.rating" disabled show-score />
          <span v-if="ev.comment" style="margin-left: 8px">{{ ev.comment }}</span>
        </div>
      </el-card>

      <el-card v-if="detail.contact_records.length" shadow="never" style="margin-bottom: 16px">
        <template #header>联系记录（公开）</template>
        <div v-for="record in detail.contact_records" :key="record.id" style="margin-bottom: 4px">
          <el-tag size="small">{{ record.method }}</el-tag>
          <span style="margin-left: 8px">{{ record.result }}</span>
          <span class="muted" style="margin-left: 8px">{{ record.created_at }}</span>
        </div>
      </el-card>

      <div v-if="detail.images.length" style="display: flex; gap: 8px; margin-bottom: 16px; flex-wrap: wrap">
        <SecureImage
          v-for="img in detail.images"
          :key="img.image_id"
          :src="img.url ?? undefined"
          style="width: 120px; height: 120px; object-fit: cover; border-radius: 4px"
          fit="cover"
        />
      </div>

      <el-button @click="router.back">返回</el-button>
    </template>
  </div>
</template>
