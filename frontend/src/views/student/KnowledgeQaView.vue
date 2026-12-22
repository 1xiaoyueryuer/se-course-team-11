<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from "vue";

import { apiErrorMessage } from "@/api/client";
import {
  fetchKnowledgeQa,
  fetchKnowledgeQaDetail,
  fetchKnowledgeQaImage,
  fetchKnowledgeQaStats,
} from "@/api/knowledge";
import type {
  KnowledgeQaDetail,
  KnowledgeQaItem,
  KnowledgeQaStats,
  QaEventStatus,
  QaStatus,
  TicketSort,
} from "@/types/api";
import { formatDateTime } from "@/utils/format";

const QA_STATUS_OPTIONS: { label: string; value: QaStatus }[] = [
  { label: "已提交", value: "submitted" },
  { label: "已回复", value: "replied" },
  { label: "已评价", value: "closed" },
];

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

const pageSize = 10;

const stats = ref<KnowledgeQaStats | null>(null);
const statsLoading = ref(true);
const statsError = ref("");

const items = ref<KnowledgeQaItem[]>([]);
const total = ref(0);
const page = ref(1);
const loading = ref(true);
const errorMessage = ref("");

const filters = reactive({
  unit_name: "",
  status: "" as QaStatus | "",
  keyword: "",
  sort: "latest" as TicketSort,
});

const drawerVisible = ref(false);
const detailLoading = ref(false);
const detailError = ref("");
const detail = ref<KnowledgeQaDetail | null>(null);
const imageUrls = reactive<Record<string, string>>({});
const imageFailures = reactive<Record<string, boolean>>({});

async function loadStats(): Promise<void> {
  statsLoading.value = true;
  statsError.value = "";
  try {
    stats.value = await fetchKnowledgeQaStats();
  } catch (error) {
    statsError.value = apiErrorMessage(error, "问答库统计加载失败");
  } finally {
    statsLoading.value = false;
  }
}

async function loadQa(): Promise<void> {
  loading.value = true;
  errorMessage.value = "";
  try {
    const data = await fetchKnowledgeQa({
      unit_name: filters.unit_name || undefined,
      status: filters.status || undefined,
      keyword: filters.keyword.trim() || undefined,
      page: page.value,
      page_size: pageSize,
      sort: filters.sort,
    });
    items.value = data.items;
    total.value = data.total;
  } catch (error) {
    items.value = [];
    total.value = 0;
    errorMessage.value = apiErrorMessage(error, "问答列表加载失败");
  } finally {
    loading.value = false;
  }
}

function applyFilters(): void {
  page.value = 1;
  void loadQa();
}

function resetFilters(): void {
  filters.unit_name = "";
  filters.status = "";
  filters.keyword = "";
  filters.sort = "latest";
  applyFilters();
}

function handlePageChange(nextPage: number): void {
  page.value = nextPage;
  void loadQa();
}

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

async function openDetail(qaId: number): Promise<void> {
  drawerVisible.value = true;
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

function handleDrawerClosed(): void {
  detail.value = null;
  detailError.value = "";
  releaseImageUrls();
}

onMounted(() => {
  void loadStats();
  void loadQa();
});

onBeforeUnmount(releaseImageUrls);
</script>

<template>
  <section class="page-section">
    <header class="page-header">
      <div>
        <h1 class="page-title">意见通问答库</h1>
        <p class="page-subtitle">
          来自“宁波大学意见通”的历史问答快照，用于后续智能体检索；仅限已登录账号浏览。
        </p>
      </div>
    </header>

    <div v-if="statsLoading" class="stats-grid">
      <el-skeleton v-for="index in 4" :key="index" animated :rows="2" class="skeleton-card" />
    </div>
    <el-alert
      v-else-if="statsError"
      :title="statsError"
      type="warning"
      :closable="false"
      show-icon
      class="inline-alert"
    >
      <el-button size="small" text type="primary" @click="loadStats">重试加载统计</el-button>
    </el-alert>
    <div v-else-if="stats" class="stats-grid">
      <el-card shadow="never" class="stat-card">
        <div class="stat-label">问答总量</div>
        <div class="stat-value">{{ stats.total }}</div>
        <div class="stat-hint">覆盖 {{ stats.unit_count }} 个单位</div>
      </el-card>
      <el-card shadow="never" class="stat-card">
        <div class="stat-label">已回复</div>
        <div class="stat-value">{{ stats.status_counts.replied }}</div>
        <div class="stat-hint">待回复 {{ stats.status_counts.submitted }}</div>
      </el-card>
      <el-card shadow="never" class="stat-card">
        <div class="stat-label">已评价</div>
        <div class="stat-value">{{ stats.status_counts.closed }}</div>
        <div class="stat-hint">已完结的问答</div>
      </el-card>
      <el-card shadow="never" class="stat-card">
        <div class="stat-label">图片素材</div>
        <div class="stat-value">{{ stats.image_count }}</div>
        <div class="stat-hint">随问答归档的图片</div>
      </el-card>
    </div>

    <div class="content-card filter-card">
      <el-form class="filter-form" :inline="true" @submit.prevent="applyFilters">
        <el-form-item label="单位">
          <el-select
            v-model="filters.unit_name"
            clearable
            filterable
            placeholder="全部单位"
            class="filter-unit"
          >
            <el-option
              v-for="unit in stats?.units ?? []"
              :key="unit.unit_name"
              :label="`${unit.unit_name}（${unit.count}）`"
              :value="unit.unit_name"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select
            v-model="filters.status"
            clearable
            placeholder="全部状态"
            class="filter-select"
          >
            <el-option
              v-for="option in QA_STATUS_OPTIONS"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="关键词">
          <el-input
            v-model="filters.keyword"
            clearable
            maxlength="100"
            placeholder="搜索问题或回复"
            class="filter-keyword"
          />
        </el-form-item>
        <el-form-item label="排序">
          <el-select v-model="filters.sort" class="filter-sort">
            <el-option label="最新提问" value="latest" />
            <el-option label="最早提问" value="oldest" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit">搜索</el-button>
          <el-button @click="resetFilters">重置</el-button>
        </el-form-item>
      </el-form>
    </div>

    <div class="content-card table-card">
      <el-alert
        v-if="errorMessage"
        :title="errorMessage"
        type="error"
        :closable="false"
        show-icon
        class="inline-alert"
      >
        <el-button size="small" text type="primary" @click="loadQa">重新加载</el-button>
      </el-alert>
      <el-table
        v-else
        v-loading="loading"
        :data="items"
        row-key="id"
        stripe
        empty-text="暂无可浏览的问答记录"
      >
        <el-table-column label="提问时间" width="170">
          <template #default="{ row }">
            {{ formatDateTime(row.asked_at) }}
          </template>
        </el-table-column>
        <el-table-column prop="unit_name" label="受理单位" width="180" show-overflow-tooltip />
        <el-table-column label="问题摘要" min-width="300" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.question_excerpt }}
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="STATUS_TAG_TYPES[row.status as QaStatus]" effect="light" round>
              {{ QA_STATUS_LABELS[row.status as QaStatus] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="信息" width="130">
          <template #default="{ row }">
            <span class="meta-text">{{ row.event_count }} 条节点</span>
            <span v-if="row.image_count" class="meta-text"> · {{ row.image_count }} 图</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="90" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openDetail(row.id)">查看</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="!errorMessage" class="pagination-row">
        <el-pagination
          :current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="total, prev, pager, next"
          background
          @current-change="handlePageChange"
        />
      </div>
    </div>

    <el-drawer
      v-model="drawerVisible"
      title="问答详情"
      size="760px"
      destroy-on-close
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
      />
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
  </section>
</template>

<style scoped>
.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 20px;
}

.stat-card {
  border-radius: 12px;
}

.stat-label {
  font-size: 13px;
  color: #606266;
}

.stat-value {
  margin: 8px 0 4px;
  font-size: 28px;
  font-weight: 600;
  color: #303133;
}

.stat-hint {
  font-size: 12px;
  color: #909399;
}

.filter-unit {
  width: 220px;
}

.filter-select,
.filter-sort {
  width: 150px;
}

.filter-keyword {
  width: 230px;
}

.table-card {
  padding: 8px 4px 4px;
}

.inline-alert {
  margin-bottom: 16px;
}

.meta-text {
  font-size: 13px;
  color: #606266;
}

.skeleton-card {
  padding: 18px;
  background: #ffffff;
  border: 1px solid #e4e7ed;
  border-radius: 12px;
}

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

@media (max-width: 960px) {
  .stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
