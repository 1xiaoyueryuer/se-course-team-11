<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { apiErrorStatus, apiErrorMessage } from "@/api/client";
import { fetchTicketDetail } from "@/api/tickets";
import StatusTag from "@/components/StatusTag.vue";
import TicketImageGallery from "@/components/TicketImageGallery.vue";
import TicketTimeline from "@/components/TicketTimeline.vue";
import type { TicketDetail } from "@/types/api";
import { displayStudentName, formatDateTime } from "@/utils/format";

const route = useRoute();
const router = useRouter();

const detail = ref<TicketDetail | null>(null);
const loading = ref(true);
const errorMessage = ref("");
const notFound = ref(false);

const ticketId = computed(() => Number(route.params.id));

async function loadDetail(): Promise<void> {
  if (!Number.isInteger(ticketId.value) || ticketId.value <= 0) {
    notFound.value = true;
    loading.value = false;
    detail.value = null;
    return;
  }
  loading.value = true;
  errorMessage.value = "";
  notFound.value = false;
  try {
    detail.value = await fetchTicketDetail(ticketId.value);
  } catch (error) {
    detail.value = null;
    if (apiErrorStatus(error) === 404) {
      notFound.value = true;
    } else {
      errorMessage.value = apiErrorMessage(error, "问题详情加载失败");
    }
  } finally {
    loading.value = false;
  }
}

function goSquare(): void {
  void router.push({ name: "student-tickets" });
}

onMounted(() => {
  void loadDetail();
});

watch(ticketId, () => {
  void loadDetail();
});
</script>

<template>
  <section class="page-section">
    <header class="page-header">
      <div>
        <h1 class="page-title">问题详情</h1>
        <p v-if="detail" class="page-subtitle">单号 {{ detail.ticket.public_no }}</p>
        <p v-else class="page-subtitle">查看问题正文、图片与单位处理进度。</p>
      </div>
      <div class="page-actions">
        <el-button @click="goSquare">返回问题广场</el-button>
      </div>
    </header>

    <div v-if="loading" class="content-card">
      <el-skeleton animated :rows="8" />
    </div>

    <el-alert
      v-else-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
    >
      <el-button size="small" text type="primary" @click="loadDetail">重新加载</el-button>
    </el-alert>

    <el-result
      v-else-if="notFound || !detail"
      icon="warning"
      title="问题不存在或无权访问"
      sub-title="该问题可能已被删除，或当前账号没有查看权限。"
    >
      <template #extra>
        <el-button type="primary" @click="goSquare">返回问题广场</el-button>
      </template>
    </el-result>

    <template v-else>
      <div class="content-card detail-card">
        <div class="detail-top">
          <div class="detail-unit">{{ detail.ticket.unit.name }}</div>
          <StatusTag :status="detail.ticket.status" />
        </div>
        <div class="detail-meta">
          <span>提交时间：{{ formatDateTime(detail.ticket.created_at) }}</span>
          <span>最近更新：{{ formatDateTime(detail.ticket.updated_at) }}</span>
        </div>
        <div class="detail-content">{{ detail.ticket.content }}</div>
      </div>

      <div class="content-card detail-card">
        <h2 class="section-title">提问人信息</h2>
        <template v-if="detail.student">
          <div class="info-list">
            <span>姓名/学号：{{ displayStudentName(detail.student) }}</span>
            <span v-if="detail.ticket.contact_phone">
              预留电话：{{ detail.ticket.contact_phone }}
            </span>
          </div>
        </template>
        <el-alert
          v-else
          title="提问人信息仅本人和受理单位可见"
          type="info"
          :closable="false"
          show-icon
        />
      </div>

      <div v-if="detail.images.length" class="content-card detail-card">
        <h2 class="section-title">问题图片</h2>
        <TicketImageGallery :ticket-id="ticketId" :images="detail.images" />
      </div>

      <div class="content-card detail-card">
        <h2 class="section-title">处理进度</h2>
        <TicketTimeline :events="detail.events" />
      </div>
    </template>
  </section>
</template>

<style scoped>
.detail-card {
  margin-bottom: 16px;
}

.detail-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.detail-unit {
  color: #303133;
  font-size: 18px;
  font-weight: 700;
}

.detail-meta {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
  margin-top: 8px;
  color: #909399;
  font-size: 12px;
}

.detail-content {
  margin-top: 18px;
  padding-top: 18px;
  border-top: 1px solid #ebeef5;
  color: #606266;
  font-size: 15px;
  line-height: 1.85;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.section-title {
  margin: 0 0 16px;
  color: #303133;
  font-size: 16px;
}

.info-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  color: #606266;
  font-size: 14px;
}
</style>
