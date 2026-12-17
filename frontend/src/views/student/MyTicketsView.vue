<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { apiErrorMessage } from "@/api/client";
import { fetchMyTickets } from "@/api/tickets";
import TicketCard from "@/components/TicketCard.vue";
import { TICKET_STATUS_OPTIONS } from "@/components/StatusTag.vue";
import type { TicketMineItem, TicketStatus } from "@/types/api";

const router = useRouter();
const pageSize = 10;

const items = ref<TicketMineItem[]>([]);
const total = ref(0);
const page = ref(1);
const loading = ref(true);
const errorMessage = ref("");
const filters = reactive({
  status: "" as TicketStatus | "",
});

async function loadTickets(): Promise<void> {
  loading.value = true;
  errorMessage.value = "";
  try {
    const data = await fetchMyTickets({
      status: filters.status || undefined,
      page: page.value,
      page_size: pageSize,
    });
    items.value = data.items;
    total.value = data.total;
  } catch (error) {
    items.value = [];
    total.value = 0;
    errorMessage.value = apiErrorMessage(error, "我的提问加载失败");
  } finally {
    loading.value = false;
  }
}

function applyFilter(): void {
  page.value = 1;
  void loadTickets();
}

function goCreate(): void {
  void router.push({ name: "student-ticket-create" });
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
        <h1 class="page-title">我的提问</h1>
        <p class="page-subtitle">查看本人提交的问题、当前状态与最近进展。</p>
      </div>
      <div class="page-actions">
        <el-button type="primary" size="large" @click="goCreate">我要提问</el-button>
      </div>
    </header>

    <div class="content-card filter-card">
      <el-form :inline="true" @submit.prevent="applyFilter">
        <el-form-item label="状态">
          <el-select
            v-model="filters.status"
            clearable
            placeholder="全部状态"
            class="filter-select"
            @change="applyFilter"
          >
            <el-option
              v-for="option in TICKET_STATUS_OPTIONS"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit">筛选</el-button>
        </el-form-item>
      </el-form>
    </div>

    <div v-if="loading" class="ticket-list">
      <el-skeleton v-for="index in 3" :key="index" animated :rows="3" class="skeleton-row" />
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
          :to="`/student/tickets/${item.id}`"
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

    <el-empty v-else description="还没有提问">
      <el-button type="primary" @click="goCreate">我要提问</el-button>
    </el-empty>
  </section>
</template>

<style scoped>
.filter-select {
  width: 160px;
  margin-right: 8px;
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
