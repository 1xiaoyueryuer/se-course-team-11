<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { apiErrorMessage } from "@/api/client";
import { fetchKnowledgeQa, fetchKnowledgeQaStats } from "@/api/knowledge";
import { fetchPublicTickets } from "@/api/tickets";
import { fetchUnits } from "@/api/units";
import KnowledgeQaDrawer from "@/components/KnowledgeQaDrawer.vue";
import { TICKET_STATUS_OPTIONS } from "@/components/StatusTag.vue";
import TicketCard from "@/components/TicketCard.vue";
import UnitSelect from "@/components/UnitSelect.vue";
import type {
  KnowledgeQaItem,
  QaStatus,
  SquareItem,
  SquareSource,
  TicketListItem,
  TicketSort,
  TicketStatus,
  Unit,
} from "@/types/api";

const router = useRouter();
const pageSize = 12;
// 每个来源单次最多取 50 条；“全部来源”按时间合并时按需回溯前缀。
const upstreamPageSize = 50;
// “全部来源”最多合并展示前 300 条，更早记录请切换来源或用筛选条件。
const maxMergedItems = 300;

const QA_STATUS_LABELS: Record<QaStatus, string> = {
  submitted: "已提交",
  replied: "已回复",
  closed: "已评价",
};

const units = ref<Unit[]>([]);
const unitsLoading = ref(false);
const unitsError = ref("");

const qaTotal = ref(0);

const items = ref<SquareItem[]>([]);
const total = ref(0);
const page = ref(1);
const loading = ref(true);
const errorMessage = ref("");
const limitHit = ref(false);

const drawerVisible = ref(false);
const activeQaId = ref<number | null>(null);

const filters = reactive({
  source: "" as SquareSource | "",
  unit_id: null as number | null,
  status: "" as TicketStatus | "",
  keyword: "",
  sort: "latest" as TicketSort,
});

const sourceOptions = computed(() => [
  { label: "全部来源", value: "" as SquareSource | "" },
  { label: "学生提问", value: "ticket" as SquareSource | "" },
  {
    label: qaTotal.value > 0 ? `意见通问答（${qaTotal.value}）` : "意见通问答",
    value: "qa" as SquareSource | "",
  },
]);

const selectedUnitName = computed(
  () => units.value.find((unit) => unit.id === filters.unit_id)?.name ?? undefined,
);

// 意见通问答没有“处理中”状态；选了该状态时不应把它透传给知识服务。
const qaStatusFilter = computed<QaStatus | undefined>(() => {
  if (filters.status === "" || filters.status === "processing") {
    return undefined;
  }
  return filters.status;
});

const qaProcessingSelected = computed(
  () => filters.status === "processing" && filters.source !== "ticket",
);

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

async function loadQaTotal(): Promise<void> {
  try {
    const stats = await fetchKnowledgeQaStats();
    qaTotal.value = stats.total;
  } catch {
    qaTotal.value = 0;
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
    status_label: QA_STATUS_LABELS[item.status],
    created_at: item.asked_at ?? item.collected_at,
    image_count: item.image_count,
  };
}

async function collectPages<T>(
  fetchPage: (page: number, pageSize: number) => Promise<{ items: T[]; total: number }>,
  needed: number,
): Promise<{ items: T[]; total: number }> {
  const collected: T[] = [];
  let reportedTotal = 0;
  let nextPage = 1;
  while (collected.length < needed) {
    const size = Math.min(upstreamPageSize, needed - collected.length);
    const data = await fetchPage(nextPage, size);
    reportedTotal = data.total;
    collected.push(...data.items);
    if (data.items.length < size || collected.length >= reportedTotal) {
      break;
    }
    nextPage += 1;
  }
  return { items: collected, total: reportedTotal };
}

function mergeByTime(list: SquareItem[]): SquareItem[] {
  const oldestFirst = filters.sort === "oldest";
  const kindRank = (kind: SquareSource): number => (kind === "ticket" ? 0 : 1);
  return [...list].sort((left, right) => {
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

async function loadTicketsOnly(): Promise<void> {
  const data = await fetchPublicTickets({
    unit_id: filters.unit_id ?? undefined,
    status: filters.status || undefined,
    keyword: filters.keyword.trim() || undefined,
    page: page.value,
    page_size: pageSize,
    sort: filters.sort,
  });
  items.value = data.items.map(toTicketItem);
  total.value = data.total;
}

async function loadQaOnly(): Promise<void> {
  if (qaProcessingSelected.value) {
    items.value = [];
    total.value = 0;
    return;
  }
  const data = await fetchKnowledgeQa({
    unit_name: selectedUnitName.value,
    status: qaStatusFilter.value,
    keyword: filters.keyword.trim() || undefined,
    page: page.value,
    page_size: pageSize,
    sort: filters.sort,
  });
  items.value = data.items.map(toQaItem);
  total.value = data.total;
}

async function loadMerged(): Promise<void> {
  const needed = page.value * pageSize;
  const [tickets, qas] = await Promise.all([
    collectPages<TicketListItem>(
      (nextPage, size) =>
        fetchPublicTickets({
          unit_id: filters.unit_id ?? undefined,
          status: filters.status || undefined,
          keyword: filters.keyword.trim() || undefined,
          page: nextPage,
          page_size: size,
          sort: filters.sort,
        }),
      needed,
    ),
    qaProcessingSelected.value
      ? Promise.resolve({ items: [] as KnowledgeQaItem[], total: 0 })
      : collectPages<KnowledgeQaItem>(
          (nextPage, size) =>
            fetchKnowledgeQa({
              unit_name: selectedUnitName.value,
              status: qaStatusFilter.value,
              keyword: filters.keyword.trim() || undefined,
              page: nextPage,
              page_size: size,
              sort: filters.sort,
            }),
          needed,
        ),
  ]);
  const merged = mergeByTime([...tickets.items.map(toTicketItem), ...qas.items.map(toQaItem)]);
  items.value = merged.slice(needed - pageSize, needed);
  const mergedTotal = tickets.total + qas.total;
  total.value = Math.min(mergedTotal, maxMergedItems);
  limitHit.value = mergedTotal > maxMergedItems;
}

async function loadFeed(): Promise<void> {
  loading.value = true;
  errorMessage.value = "";
  limitHit.value = false;
  try {
    if (filters.source === "ticket") {
      await loadTicketsOnly();
    } else if (filters.source === "qa") {
      await loadQaOnly();
    } else {
      await loadMerged();
    }
  } catch (error) {
    items.value = [];
    total.value = 0;
    errorMessage.value = apiErrorMessage(error, "问题列表加载失败");
  } finally {
    loading.value = false;
  }
}

function applyFilters(): void {
  page.value = 1;
  void loadFeed();
}

function resetFilters(): void {
  filters.source = "";
  filters.unit_id = null;
  filters.status = "";
  filters.keyword = "";
  filters.sort = "latest";
  applyFilters();
}

function goCreate(): void {
  void router.push({ name: "student-ticket-create" });
}

function handlePageChange(nextPage: number): void {
  page.value = nextPage;
  void loadFeed();
}

function openItem(item: SquareItem): void {
  if (item.kind === "qa") {
    activeQaId.value = item.id;
    drawerVisible.value = true;
    return;
  }
  void router.push(`/student/tickets/${item.id}`);
}

onMounted(() => {
  void loadUnits();
  void loadQaTotal();
  void loadFeed();
});
</script>

<template>
  <section class="page-section">
    <header class="page-header">
      <div>
        <h1 class="page-title">问题广场</h1>
        <p class="page-subtitle">
          查看公开问题、单位回复与处理进度；已并入“宁波大学意见通”的历史问答，仅登录账号可见。
        </p>
      </div>
      <div class="page-actions">
        <el-button type="primary" size="large" @click="goCreate">我要提问</el-button>
      </div>
    </header>

    <div class="content-card filter-card">
      <el-form class="filter-form" :inline="true" @submit.prevent="applyFilters">
        <el-form-item label="来源">
          <el-select v-model="filters.source" class="filter-source" @change="applyFilters">
            <el-option
              v-for="option in sourceOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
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
            placeholder="搜索问题正文或回复"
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
      <p v-if="qaProcessingSelected" class="filter-note">
        意见通问答没有“处理中”状态，切换到该状态时不会显示意见通记录。
      </p>
      <p v-if="limitHit" class="filter-note">
        “全部来源”按时间合并展示最新 {{ maxMergedItems }} 条；更早记录请切换“意见通问答”或用关键词筛选。
      </p>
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
      v-else-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
      class="inline-alert"
    >
      <el-button size="small" text type="primary" @click="loadFeed">重新加载</el-button>
    </el-alert>

    <template v-else-if="items.length">
      <div class="ticket-grid">
        <TicketCard
          v-for="item in items"
          :key="`${item.kind}-${item.id}`"
          :ticket="item"
          show-image-count
          :source-label="item.kind === 'qa' ? '意见通问答' : ''"
          :status-label="item.status_label ?? ''"
          :created-label="item.kind === 'qa' ? '提问' : '提交'"
          @open="openItem(item)"
        />
      </div>
      <div class="pagination-row">
        <el-pagination
          :current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="prev, pager, next"
          background
          @current-change="handlePageChange"
        />
      </div>
    </template>

    <el-empty v-else description="暂无符合条件的公开问题">
      <el-button type="primary" @click="goCreate">我要提问</el-button>
    </el-empty>

    <KnowledgeQaDrawer v-model="drawerVisible" :qa-id="activeQaId" />
  </section>
</template>

<style scoped>
.filter-source,
.filter-select,
.filter-sort {
  width: 160px;
}

.filter-unit {
  width: 200px;
}

.filter-keyword {
  width: 220px;
}

.filter-note {
  margin: 0;
  font-size: 12px;
  color: #e6a23c;
  line-height: 1.6;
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
</style>
