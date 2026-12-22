<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { useRouter } from "vue-router";

import { apiErrorMessage } from "@/api/client";
import { fetchKnowledgeQa } from "@/api/knowledge";
import { fetchPublicTickets } from "@/api/tickets";
import { fetchUnits } from "@/api/units";
import { TICKET_STATUS_OPTIONS } from "@/components/StatusTag.vue";
import TicketCard from "@/components/TicketCard.vue";
import UnitSelect from "@/components/UnitSelect.vue";
import type {
  KnowledgeQaItem,
  QaStatus,
  SquareItem,
  TicketListItem,
  TicketSort,
  TicketStatus,
  Unit,
} from "@/types/api";

const router = useRouter();
// 每次向下滚动追加的卡片数量。
const chunkSize = 12;
// 每个来源单次向服务端请求的上限（knowledge 列表接口上限即 50）。
const upstreamPageSize = 50;

const units = ref<Unit[]>([]);
const unitsLoading = ref(false);
const unitsError = ref("");

const items = ref<SquareItem[]>([]);
const total = ref(0);
const loading = ref(true);
const loadingMore = ref(false);
const errorMessage = ref("");

const filters = reactive({
  unit_id: null as number | null,
  status: "" as TicketStatus | "",
  keyword: "",
  sort: "latest" as TicketSort,
});

const sentinel = ref<HTMLElement | null>(null);
const hasMore = computed(() => items.value.length < total.value);

// 两个来源各自的前缀缓存：要展示合并后的前 N 条，两边各需已取到前 N 条（或已取完）。
let ticketItems: SquareItem[] = [];
let qaItems: SquareItem[] = [];
let ticketTotal = 0;
let qaTotal = 0;
let ticketPage = 1;
let qaPage = 1;
let ticketDone = false;
let qaDone = false;
let observer: IntersectionObserver | null = null;

const selectedUnitName = computed(
  () => units.value.find((unit) => unit.id === filters.unit_id)?.name ?? undefined,
);

// 数据里没有“处理中”这一档；选了它时不需要向该来源取数。
const qaStatusUnsupported = computed(() => filters.status === "processing");

const qaStatusFilter = computed<QaStatus | undefined>(() => {
  if (filters.status === "" || filters.status === "processing") {
    return undefined;
  }
  return filters.status;
});

async function loadUnits(): Promise<void> {
  unitsLoading.value = true;
  unitsError.value = "";
  try {
    units.value = await fetchUnits();
  } catch (error) {
    unitsError.value = apiErrorMessage(error, "单位列表加载失败");
  } finally {
    unitsLoading.value = false;
  }
}

function toTicketItem(item: TicketListItem): SquareItem {
  return {
    kind: "ticket",
    id: item.id,
    public_no: item.public_no,
    unit: item.unit,
    content_excerpt: item.content_excerpt,
    status: item.status,
    created_at: item.created_at,
    image_count: item.image_count,
  };
}

function toQaItem(item: KnowledgeQaItem): SquareItem {
  return {
    kind: "qa",
    id: item.id,
    public_no: "",
    unit: item.unit_name ? { name: item.unit_name } : undefined,
    content_excerpt: item.question_excerpt,
    status: item.status,
    created_at: item.asked_at ?? item.collected_at,
    image_count: item.image_count,
  };
}

function mergeByTime(list: SquareItem[]): SquareItem[] {
  const oldestFirst = filters.sort === "oldest";
  const kindRank = (kind: SquareItem["kind"]): number => (kind === "ticket" ? 0 : 1);
  return list.sort((left, right) => {
    const leftTime = Date.parse(left.created_at);
    const rightTime = Date.parse(right.created_at);
    if (leftTime !== rightTime) {
      return oldestFirst ? leftTime - rightTime : rightTime - leftTime;
    }
    const rank = kindRank(left.kind) - kindRank(right.kind);
    if (rank !== 0) {
      return rank;
    }
    return oldestFirst ? left.id - right.id : right.id - left.id;
  });
}

function resetCaches(): void {
  ticketItems = [];
  qaItems = [];
  ticketTotal = 0;
  qaTotal = 0;
  ticketPage = 1;
  qaPage = 1;
  ticketDone = false;
  qaDone = qaStatusUnsupported.value;
}

function bufferReady(needed: number): boolean {
  return (ticketDone || ticketItems.length >= needed) && (qaDone || qaItems.length >= needed);
}

async function fetchTicketChunk(): Promise<void> {
  const data = await fetchPublicTickets({
    unit_id: filters.unit_id ?? undefined,
    status: filters.status || undefined,
    keyword: filters.keyword.trim() || undefined,
    page: ticketPage,
    page_size: upstreamPageSize,
    sort: filters.sort,
  });
  ticketItems.push(...data.items.map(toTicketItem));
  ticketTotal = data.total;
  ticketPage += 1;
  if (data.items.length < upstreamPageSize || ticketItems.length >= ticketTotal) {
    ticketDone = true;
  }
}

async function fetchQaChunk(): Promise<void> {
  const data = await fetchKnowledgeQa({
    unit_name: selectedUnitName.value,
    status: qaStatusFilter.value,
    keyword: filters.keyword.trim() || undefined,
    page: qaPage,
    page_size: upstreamPageSize,
    sort: filters.sort,
  });
  qaItems.push(...data.items.map(toQaItem));
  qaTotal = data.total;
  qaPage += 1;
  if (data.items.length < upstreamPageSize || qaItems.length >= qaTotal) {
    qaDone = true;
  }
}

/** 保证两个来源的缓存都覆盖到合并后的第 needed 条（或该来源已取完）。 */
async function ensureBuffered(needed: number): Promise<void> {
  while (!bufferReady(needed)) {
    const tasks: Promise<void>[] = [];
    if (!ticketDone && ticketItems.length < needed) {
      tasks.push(fetchTicketChunk());
    }
    if (!qaDone && qaItems.length < needed) {
      tasks.push(fetchQaChunk());
    }
    if (tasks.length === 0) {
      break;
    }
    await Promise.all(tasks);
  }
}

function syncView(): void {
  total.value = ticketTotal + qaTotal;
  items.value = mergeByTime([...ticketItems, ...qaItems]).slice(0, Math.max(0, renderCount));
}

// 已请求渲染的条数；需与缓存对齐后再切片。
let renderCount = chunkSize;

async function loadFirstChunk(): Promise<void> {
  loading.value = true;
  loadingMore.value = false;
  errorMessage.value = "";
  resetCaches();
  renderCount = chunkSize;
  items.value = [];
  total.value = 0;
  try {
    await ensureBuffered(renderCount);
    syncView();
  } catch (error) {
    items.value = [];
    total.value = 0;
    errorMessage.value = apiErrorMessage(error, "问题列表加载失败");
  } finally {
    loading.value = false;
  }
}

async function loadMore(): Promise<void> {
  if (loading.value || loadingMore.value || !hasMore.value) {
    return;
  }
  loadingMore.value = true;
  errorMessage.value = "";
  try {
    renderCount += chunkSize;
    await ensureBuffered(renderCount);
    syncView();
  } catch (error) {
    errorMessage.value = apiErrorMessage(error, "加载更多问题失败");
  } finally {
    loadingMore.value = false;
  }
}

function applyFilters(): void {
  void loadFirstChunk();
}

function resetFilters(): void {
  filters.unit_id = null;
  filters.status = "";
  filters.keyword = "";
  filters.sort = "latest";
  applyFilters();
}

function goCreate(): void {
  void router.push({ name: "student-ticket-create" });
}

function openItem(item: SquareItem): void {
  const name = item.kind === "qa" ? "student-question-detail" : "student-ticket-detail";
  void router.push({ name, params: { id: String(item.id) } });
}

function setupObserver(): void {
  if (typeof IntersectionObserver === "undefined") {
    return;
  }
  observer = new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        void loadMore();
      }
    },
    { rootMargin: "400px 0px" },
  );
  watch(
    sentinel,
    (element) => {
      observer?.disconnect();
      if (element) {
        observer?.observe(element);
      }
    },
    { immediate: true },
  );
}

onMounted(() => {
  void loadUnits();
  void loadFirstChunk();
  void nextTick(setupObserver);
});

onBeforeUnmount(() => {
  observer?.disconnect();
  observer = null;
});
</script>

<template>
  <section class="page-section">
    <header class="page-header">
      <div>
        <h1 class="page-title">问题广场</h1>
        <p class="page-subtitle">查看公开问题、单位回复与处理进度；按时间排列，向下滚动可加载更早的问题。</p>
      </div>
      <div class="page-actions">
        <el-button type="primary" size="large" @click="goCreate">我要提问</el-button>
      </div>
    </header>

    <div class="content-card filter-card">
      <el-form class="filter-form" :inline="true" @submit.prevent="applyFilters">
        <el-form-item label="单位">
          <div class="filter-unit">
            <UnitSelect
              v-model="filters.unit_id"
              :units="units"
              :loading="unitsLoading"
              clearable
              placeholder="全部单位"
            />
          </div>
        </el-form-item>
        <el-form-item label="状态">
          <el-select
            v-model="filters.status"
            clearable
            placeholder="全部状态"
            class="filter-select"
          >
            <el-option
              v-for="option in TICKET_STATUS_OPTIONS"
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
            <el-option label="最新" value="latest" />
            <el-option label="最早" value="oldest" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit">搜索</el-button>
          <el-button @click="resetFilters">重置</el-button>
        </el-form-item>
      </el-form>
    </div>

    <el-alert
      v-if="unitsError"
      :title="unitsError"
      type="warning"
      :closable="false"
      show-icon
      class="inline-alert"
    >
      <el-button size="small" text type="primary" @click="loadUnits">重试加载单位</el-button>
    </el-alert>

    <div v-if="loading" class="ticket-grid">
      <el-skeleton v-for="index in 4" :key="index" animated :rows="3" class="skeleton-card" />
    </div>

    <el-alert
      v-else-if="errorMessage && !items.length"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
      class="inline-alert"
    >
      <el-button size="small" text type="primary" @click="loadFirstChunk">重新加载</el-button>
    </el-alert>

    <template v-else-if="items.length">
      <div class="ticket-grid">
        <TicketCard
          v-for="item in items"
          :key="`${item.kind}-${item.id}`"
          :ticket="item"
          created-label="提问"
          show-image-count
          :show-public-no="false"
          @open="openItem(item)"
        />
      </div>
      <el-alert
        v-if="errorMessage"
        :title="errorMessage"
        type="error"
        :closable="false"
        show-icon
        class="inline-alert"
      >
        <el-button size="small" text type="primary" @click="loadMore">重试加载更多</el-button>
      </el-alert>
      <p class="load-status">
        <template v-if="loadingMore">正在加载更早的问题…</template>
        <template v-else-if="hasMore">已加载 {{ items.length }} / 共 {{ total }} 条</template>
        <template v-else>已加载全部 {{ total }} 条问题</template>
      </p>
    </template>

    <el-empty v-else description="暂无符合条件的公开问题">
      <el-button type="primary" @click="goCreate">我要提问</el-button>
    </el-empty>

    <div ref="sentinel" class="scroll-sentinel" aria-hidden="true"></div>
  </section>
</template>

<style scoped>
.filter-unit {
  width: 200px;
}

.filter-select,
.filter-sort {
  width: 150px;
}

.filter-keyword {
  width: 220px;
}

.skeleton-card {
  padding: 18px;
  background: #ffffff;
  border: 1px solid #e4e7ed;
  border-radius: 12px;
}

.inline-alert {
  margin-bottom: 16px;
}

.load-status {
  margin: 20px 0 0;
  text-align: center;
  color: #909399;
  font-size: 13px;
}

.scroll-sentinel {
  height: 1px;
}

/* 浏览器自带的渲染跳过：卡片出屏后不参与渲染，滚动长列表时避免大量重排。 */
.ticket-grid :deep(.ticket-card) {
  content-visibility: auto;
  contain-intrinsic-size: auto 230px;
}
</style>
