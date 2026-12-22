<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { apiErrorMessage, apiErrorStatus } from "@/api/client";
import { fetchKnowledgeQaDetail, fetchKnowledgeQaImage } from "@/api/knowledge";
import StatusTag from "@/components/StatusTag.vue";
import type {
  KnowledgeQaDetail,
  KnowledgeQaImage,
  QaEventStatus,
  QaStatus,
  TicketStatus,
} from "@/types/api";
import { formatDateTime } from "@/utils/format";

const route = useRoute();
const router = useRouter();

const detail = ref<KnowledgeQaDetail | null>(null);
const loading = ref(true);
const errorMessage = ref("");
const notFound = ref(false);
const objectUrls = ref<Record<number, string>>({});
const failedImages = ref<Record<number, boolean>>({});

const qaId = computed(() => Number(route.params.id));

// 进度文案与工单时间线保持一致：提交问题 / 单位回复 / 关闭问题；追问为语料独有节点。
const EVENT_LABELS: Record<QaEventStatus, string> = {
  submitted: "提交问题",
  replied: "单位回复",
  closed: "关闭问题",
  followup: "追问",
};

const EVENT_TAG_TYPES: Record<QaEventStatus, "primary" | "success" | "info" | "warning"> = {
  submitted: "primary",
  replied: "success",
  closed: "info",
  followup: "warning",
};

const EVENT_STATUS: Record<Exclude<QaEventStatus, "followup">, TicketStatus> = {
  submitted: "submitted",
  replied: "replied",
  closed: "closed",
};

const QA_STATUS: Record<QaStatus, TicketStatus> = {
  submitted: "submitted",
  replied: "replied",
  closed: "closed",
};

const allImages = computed<KnowledgeQaImage[]>(
  () => (detail.value?.events ?? []).flatMap((event) => event.images),
);

function eventLabel(statusCode: QaEventStatus): string {
  return EVENT_LABELS[statusCode] ?? statusCode;
}

function eventTagType(statusCode: QaEventStatus): "primary" | "success" | "info" | "warning" {
  return EVENT_TAG_TYPES[statusCode] ?? "info";
}

function qaTicketStatus(status: QaStatus): TicketStatus {
  return QA_STATUS[status] ?? "submitted";
}

function releaseImages(): void {
  Object.values(objectUrls.value).forEach((url) => URL.revokeObjectURL(url));
  objectUrls.value = {};
  failedImages.value = {};
}

async function loadImages(currentQaId: number): Promise<void> {
  const images = allImages.value;
  await Promise.all(
    images.map(async (image) => {
      try {
        const blob = await fetchKnowledgeQaImage(currentQaId, image.id);
        objectUrls.value = { ...objectUrls.value, [image.id]: URL.createObjectURL(blob) };
      } catch {
        failedImages.value = { ...failedImages.value, [image.id]: true };
      }
    }),
  );
}

async function loadDetail(): Promise<void> {
  releaseImages();
  const currentQaId = qaId.value;
  if (!Number.isInteger(currentQaId) || currentQaId <= 0) {
    notFound.value = true;
    loading.value = false;
    detail.value = null;
    return;
  }
  loading.value = true;
  errorMessage.value = "";
  notFound.value = false;
  try {
    detail.value = await fetchKnowledgeQaDetail(currentQaId);
    void loadImages(currentQaId);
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

watch(qaId, () => {
  void loadDetail();
});

onBeforeUnmount(() => {
  releaseImages();
});
</script>

<template>
  <section class="page-section">
    <header class="page-header">
      <div>
        <h1 class="page-title">问题详情</h1>
        <p class="page-subtitle">查看问题正文、图片与单位处理进度。</p>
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
          <div class="detail-unit">{{ detail.qa.unit_name }}</div>
          <StatusTag :status="qaTicketStatus(detail.qa.status)" />
        </div>
        <div class="detail-meta">
          <span v-if="detail.qa.asked_at">
            提问时间：{{ formatDateTime(detail.qa.asked_at) }}
          </span>
          <span>
            最近更新：{{
              formatDateTime(detail.qa.answered_at ?? detail.qa.asked_at ?? detail.qa.collected_at)
            }}
          </span>
        </div>
        <div class="detail-content">{{ detail.qa.question }}</div>
      </div>

      <div v-if="detail.qa.answer" class="content-card detail-card">
        <h2 class="section-title">单位回复</h2>
        <div class="detail-content answered">{{ detail.qa.answer }}</div>
      </div>

      <div v-if="allImages.length" class="content-card detail-card">
        <h2 class="section-title">问题图片</h2>
        <div class="image-grid">
          <div v-for="image in allImages" :key="image.id" class="image-cell">
            <el-image
              v-if="objectUrls[image.id]"
              :src="objectUrls[image.id]"
              :preview-src-list="[objectUrls[image.id]]"
              fit="cover"
              preview-teleported
              class="image-thumb"
            />
            <el-skeleton v-else-if="!failedImages[image.id]" animated class="image-thumb" />
            <div v-else class="image-failed">图片加载失败</div>
          </div>
        </div>
      </div>

      <div class="content-card detail-card">
        <h2 class="section-title">处理进度</h2>
        <el-timeline v-if="detail.events.length" class="question-timeline">
          <el-timeline-item
            v-for="event in detail.events"
            :key="event.id"
            :type="eventTagType(event.status_code)"
            :timestamp="formatDateTime(event.occurred_at)"
            placement="top"
          >
            <div class="event-head">
              <strong>{{ eventLabel(event.status_code) }}</strong>
              <StatusTag
                v-if="event.status_code !== 'followup'"
                :status="EVENT_STATUS[event.status_code]"
              />
              <el-tag v-else size="small" type="warning">追问</el-tag>
            </div>
            <p v-if="event.content" class="event-content">{{ event.content }}</p>
            <div v-if="event.unit_name || event.unit_label" class="event-meta">
              相关单位：{{ event.unit_name || event.unit_label }}
            </div>
          </el-timeline-item>
        </el-timeline>
        <el-empty v-else description="暂无处理进度" :image-size="72" />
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

.answered {
  margin-top: 0;
  padding-top: 0;
  border-top: none;
}

.section-title {
  margin: 0 0 16px;
  color: #303133;
  font-size: 16px;
}

.image-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 12px;
}

.image-cell {
  border-radius: 8px;
  overflow: hidden;
}

.image-thumb {
  width: 100%;
  height: 140px;
}

.image-failed {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 140px;
  background: #f5f7fa;
  color: #909399;
  font-size: 13px;
}

.question-timeline {
  padding-left: 4px;
}

.event-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  color: #303133;
}

.event-content {
  margin: 10px 0 0;
  padding: 10px 12px;
  background: #f5f7fa;
  border-radius: 8px;
  color: #606266;
  line-height: 1.75;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.event-meta {
  margin-top: 8px;
  color: #909399;
  font-size: 12px;
}
</style>
