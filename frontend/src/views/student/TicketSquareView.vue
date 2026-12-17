<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { apiErrorMessage } from "@/api/client";
import { fetchPublicTickets } from "@/api/tickets";
import { fetchUnits } from "@/api/units";
import TicketCard from "@/components/TicketCard.vue";
import UnitSelect from "@/components/UnitSelect.vue";
import { TICKET_STATUS_OPTIONS } from "@/components/StatusTag.vue";
import type {
  TicketListItem,
  TicketSort,
  TicketStatus,
  Unit,
} from "@/types/api";

const router = useRouter();
const pageSize = 12;

const units = ref<Unit[]>([]);
const unitsLoading = ref(false);
const unitsError = ref("");

const items = ref<TicketListItem[]>([]);
const total = ref(0);
const page = ref(1);
const loading = ref(true);
const errorMessage = ref("");

const filters = reactive({
  unit_id: null as number | null,
  status: "" as TicketStatus | "",
  keyword: "",
  sort: "latest" as TicketSort,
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

async function loadTickets(): Promise<void> {
  loading.value = true;
  errorMessage.value = "";
  try {
    const data = await fetchPublicTickets({
      unit_id: filters.unit_id ?? undefined,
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
    errorMessage.value = apiErrorMessage(error, "问题列表加载失败");
  } finally {
    loading.value = false;
  }
}

function applyFilters(): void {
  page.value = 1;
  void loadTickets();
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

function handlePageChange(nextPage: number): void {
  page.value = nextPage;
  void loadTickets();
}

onMounted(() => {
  void loadUnits();
  void loadTickets();
});
</script>

<template>
  <section class="page-section">
    <header class="page-header">
      <div>
        <h1 class="page-title">问题广场</h1>
        <p class="page-subtitle">查看公开问题、单位回复与处理进度。</p>
      </div>
      <div class="page-actions">
        <el-button type="primary" size="large" @click="goCreate">我要提问</el-button>
      </div>
    </header>

    <div class="content-card filter-card">
      <el-form
        class="filter-form"
        :inline="true"
        @submit.prevent="applyFilters"
      >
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
            placeholder="搜索问题正文"
            class="filter-keyword"
          />
        </el-form-item>
        <el-form-item label="排序">
          <el-select v-model="filters.sort" class="filter-sort">
            <el-option label="最新提交" value="latest" />
            <el-option label="最早提交" value="oldest" />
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
      v-else-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
      class="inline-alert"
    >
      <el-button size="small" text type="primary" @click="loadTickets">重新加载</el-button>
    </el-alert>

    <template v-else-if="items.length">
      <div class="ticket-grid">
        <TicketCard
          v-for="item in items"
          :key="item.id"
          :ticket="item"
          :to="`/student/tickets/${item.id}`"
          show-image-count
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
  </section>
</template>

<style scoped>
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
