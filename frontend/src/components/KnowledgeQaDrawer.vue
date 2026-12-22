<script setup lang="ts">
import { onBeforeUnmount, reactive, ref, watch } from "vue";

import { apiErrorMessage } from "@/api/client";
import { fetchKnowledgeQaDetail, fetchKnowledgeQaImage } from "@/api/knowledge";
import type { KnowledgeQaDetail, QaEventStatus, QaStatus } from "@/types/api";
import { formatDateTime } from "@/utils/format";

const props = defineProps<{
  modelValue: boolean;
  qaId: number | null;
}>();

const emit = defineEmits<{ (e: "update:modelValue", value: boolean): void }>();

const QA_STATUS_LABELS: Record<QaStatus, string> = {
  submitted: "已提交",
  replied: "已回复",
  closed: "已评价",
};

const EVENT_STATUS_LABELS: Record<QaEventStatus, string> = {
  submitted: "已提交",
  replied: "已回复",
  closed: "已评价",
  followup: "追问",
};

const EVENT_TAG_TYPES: Record<QaEventStatus, "primary" | "success" | "info" | "warning"> = {
  submitted: "info",
  replied: "success",
  closed: "info",
  followup: "warning",
};

const STATUS_TAG_TYPES: Record<QaStatus, "success" | "info"> = {
  submitted: "info",
  replied: "success",
  closed: "info",
};

const detailLoading = ref(false);
const detailError = ref("");
const detail = ref<KnowledgeQaDetail | null>(null);
const imageUrls = reactive<Record<string, string>>({});
const imageFailures = reactive<Record<string, boolean>>({});

function imageKey(qaId: number, imageId: number): string {
  return `${qaId}-${imageId}`;
}

function releaseImageUrls(): void {
  Object.values(imageUrls).forEach((url) => URL.revokeObjectURL(url));
  Object.keys(imageUrls).forEach((key) => delete imageUrls[key]);
  Object.keys(imageFailures).forEach((key) => delete imageFailures[key]);
}

async function loadEventImages(qaId: number, current: KnowledgeQaDetail): Promise<void> {
  for (const event of current.events) {
    for (const image of event.images) {
      const key = imageKey(qaId, image.id);
      if (imageUrls[key] || imageFailures[key]) {
        continue;
      }
      try {
        const blob = await fetchKnowledgeQaImage(qaId, image.id);
        imageUrls[key] = URL.createObjectURL(blob);
      } catch {
        imageFailures[key] = true;
      }
    }
  }
}

async function load(qaId: number): Promise<void> {
  detailLoading.value = true;
  detailError.value = "";
  detail.value = null;
  releaseImageUrls();
  try {
    const current = await fetchKnowledgeQaDetail(qaId);
    detail.value = current;
    await loadEventImages(qaId, current);
  } catch (error) {
    detailError.value = apiErrorMessage(error, "问答详情加载失败");
  } finally {
    detailLoading.value = false;
  }
}

function reload(): void {
  if (props.qaId !== null) {
    void load(props.qaId);
  }
}

function handleDrawerClosed(): void {
  detail.value = null;
  detailError.value = "";
  releaseImageUrls();
}

watch(
  () => [props.modelValue, props.qaId] as const,
  ([visible, qaId]) => {
    if (visible && qaId !== null) {
      void load(qaId);
    }
  },
  { immediate: true },
);

onBeforeUnmount(releaseImageUrls);
</script>

<template>
  <el-drawer
    :model-value="props.modelValue"
    title="问答详情"
    size="760px"
    destroy-on-close
    @update:model-value="(value: boolean) => emit('update:modelValue', value)"
    @closed="handleDrawerClosed"
  >
    <div v-if="detailLoading" class="drawer-loading">
      <el-skeleton animated :rows="8" />
    </div>
    <el-alert
      v-else-if="detailError"
      :title="detailError"
      type="error"
      :closable="false"
      show-icon
    >
      <el-button size="small" text type="primary" @click="reload">
        重新加载
      </el-button>
    </el-alert>
    <div v-else-if="detail" class="qa-detail">
      <div class="detail-head">
        <h2 class="detail-title">{{ detail.qa.unit_name }}</h2>
        <el-tag :type="STATUS_TAG_TYPES[detail.qa.status]" effect="light" round>
          {{ QA_STATUS_LABELS[detail.qa.status] }}
        </el-tag>
      </div>
      <div class="detail-meta">
        <span>问答编号：{{ detail.qa.consultation_id }}</span>
        <span>提问时间：{{ formatDateTime(detail.qa.asked_at) }}</span>
        <span>回复时间：{{ formatDateTime(detail.qa.answered_at) }}</span>
        <span>归档时间：{{ formatDateTime(detail.qa.collected_at) }}</span>
      </div>

      <section class="detail-block">
        <h3 class="block-title">问题</h3>
        <p class="block-text">{{ detail.qa.question }}</p>
      </section>

      <section v-if="detail.qa.answer" class="detail-block">
        <h3 class="block-title">回复</h3>
        <p class="block-text">{{ detail.qa.answer }}</p>
      </section>

      <section class="detail-block">
        <h3 class="block-title">完整时间线</h3>
        <el-timeline>
          <el-timeline-item
            v-for="event in detail.events"
            :key="event.id"
            :timestamp="formatDateTime(event.occurred_at)"
            placement="top"
            :type="EVENT_TAG_TYPES[event.status_code]"
          >
            <div class="event-head">
              <el-tag :type="EVENT_TAG_TYPES[event.status_code]" effect="light" round>
                {{ EVENT_STATUS_LABELS[event.status_code] }}
              </el-tag>
              <span class="event-unit">
                {{ event.unit_label }}<template v-if="event.unit_name">：{{ event.unit_name }}</template>
              </span>
              <span class="event-label">{{ event.content_label }}</span>
            </div>
            <p v-if="event.content" class="event-content">{{ event.content }}</p>
            <div v-if="event.images.length" class="event-images">
              <template v-for="image in event.images" :key="image.id">
                <el-image
                  v-if="imageUrls[imageKey(detail.qa.id, image.id)]"
                  :src="imageUrls[imageKey(detail.qa.id, image.id)]"
                  :preview-src-list="[imageUrls[imageKey(detail.qa.id, image.id)]]"
                  fit="cover"
                  class="event-image"
                  :alt="image.original_name"
                  preview-teleported
                />
                <div v-else-if="imageFailures[imageKey(detail.qa.id, image.id)]" class="image-broken">
                  图片加载失败
                </div>
                <el-skeleton v-else animated class="event-image" />
              </template>
            </div>
          </el-timeline-item>
        </el-timeline>
      </section>

      <p class="source-line">
        来源：<a :href="detail.qa.source_url" target="_blank" rel="noopener noreferrer">原始页面</a>
      </p>
    </div>
  </el-drawer>
</template>

<style scoped>
.qa-detail {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.detail-head {
  display: flex;
  align-items: center;
  gap: 12px;
}

.detail-title {
  margin: 0;
  font-size: 20px;
}

.detail-meta {
  display: grid;
  gap: 4px;
  font-size: 13px;
  color: #909399;
}

.detail-block {
  padding: 14px 16px;
  background: #fafafa;
  border: 1px solid #ebeef5;
  border-radius: 10px;
}

.block-title {
  margin: 0 0 8px;
  font-size: 14px;
  color: #303133;
}

.block-text {
  margin: 0;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
  color: #303133;
}

.event-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.event-unit,
.event-label {
  font-size: 13px;
  color: #909399;
}

.event-content {
  margin: 8px 0 0;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

.event-images {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 10px;
}

.event-image {
  width: 110px;
  height: 110px;
  border-radius: 8px;
  overflow: hidden;
}

.image-broken {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 110px;
  height: 110px;
  font-size: 12px;
  color: #909399;
  background: #f5f7fa;
  border-radius: 8px;
}

.source-line {
  margin: 0;
  font-size: 13px;
  color: #909399;
}

.source-line a {
  color: #409eff;
}
</style>
