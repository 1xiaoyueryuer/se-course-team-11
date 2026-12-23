<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";

import { apiErrorMessage } from "@/api/client";
import { fetchStaffTickets } from "@/api/tickets";
import TicketCard from "@/components/TicketCard.vue";
import { TICKET_STATUS_OPTIONS } from "@/components/StatusTag.vue";
import type {
  StaffTicketItem,
  TicketSort,
  TicketStatus,
} from "@/types/api";

const pageSize = 10;

const items = ref<StaffTicketItem[]>([]);
const total = ref(0);
const page = ref(1);
const loading = ref(true);
const errorMessage = ref("");
const filters = reactive({
  status: "submitted" as TicketStatus | "",
  keyword: "",
  sort: "latest" as TicketSort,
});

async function loadTickets(): Promise<void> {
  loading.value = true;
  errorMessage.value = "";
  try {
    const data = await fetchStaffTickets({
      status: filters.status || undefined,
      keyword: filters.keyword.trim() || undefined,
      sort: filters.sort,
      page: page.value,
      page_size: pageSize,
    });
    items.value = data.items;
    total.value = data.total;
  } catch (error) {
    items.value = [];
    total.value = 0;
    errorMessage.value = apiErrorMessage(error, "本单位问题加载失败");
  } finally {
    loading.value = false;
  }
}

function applyFilters(): void {
  page.value = 1;
  void loadTickets();
}

function handlePageChange(nextPage: number): void {
  page.value = nextPage;
  void loadTickets();
}

onMounted(() => {
  void loadTickets();
});
</script>

<template>
  <section class="page-section">
    <header class="page-header">
      <div>
        <h1 class="page-title">本单位问题</h1>
        <p class="page-subtitle">查看学生提交的问题、预留电话与处理进度。</p>
      </div>
    </header>

    <div class="content-card filter-card">
      <el-form :inline="true" @submit.prevent="applyFilters">
        <el-form-item label="状态">
          <el-select
            v-model="filters.status"
            class="filter-status"
            @change="applyFilters"
          >
            <el-option label="全部状态" value="" />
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
          <el-select
            v-model="filters.sort"
            class="filter-sort"
            @change="applyFilters"
          >
            <el-option label="最新提交" value="latest" />
            <el-option label="最早提交" value="oldest" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit">搜索</el-button>
        </el-form-item>
      </el-form>
      <p class="filter-hint">
        默认筛选“已提交（待受理）”；列表按提交时间排序，可切换为全部状态。
      </p>
    </div>

    <div v-if="loading" class="ticket-list">
      <el-skeleton v-for="index in 3" :key="index" animated :rows="4" class="skeleton-row" />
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
      <div class="ticket-list">
        <TicketCard
          v-for="item in items"
          :key="item.id"
          :ticket="item"
          :to="`/staff/tickets/${item.id}`"
          show-student
          show-contact-phone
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

    <el-empty
      v-else
      :description="filters.status === 'submitted' ? '本单位暂无待处理问题' : '暂无符合条件的问题'"
    />
  </section>
</template>

<style scoped>
.filter-status,
.filter-sort {
  width: 150px;
}

.filter-keyword {
  width: 230px;
}

.filter-hint {
  margin: 0;
  color: #909399;
  font-size: 12px;
  line-height: 1.6;
}

.ticket-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.skeleton-row {
  padding: 18px;
  background: #ffffff;
  border: 1px solid #e4e7ed;
  border-radius: 12px;
}

.inline-alert {
  margin-bottom: 16px;
}
</style>
