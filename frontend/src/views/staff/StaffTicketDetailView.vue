<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";

import { apiErrorStatus, apiErrorMessage } from "@/api/client";
import { fetchStaffTicketDetail, submitStaffTicketEvent } from "@/api/tickets";
import StatusTag from "@/components/StatusTag.vue";
import TicketImageGallery from "@/components/TicketImageGallery.vue";
import TicketTimeline from "@/components/TicketTimeline.vue";
import type { TicketAction, TicketStaffDetail } from "@/types/api";
import { formatDateTime } from "@/utils/format";

const route = useRoute();
const router = useRouter();

const detail = ref<TicketStaffDetail | null>(null);
const loading = ref(true);
const errorMessage = ref("");
const notFound = ref(false);
const actionLoading = ref<TicketAction | null>(null);

const replyVisible = ref(false);
const replyContent = ref("");
const closeVisible = ref(false);
const closeContent = ref("");
const dialogSubmitting = ref(false);

const ticketId = computed(() => Number(route.params.id));
const closeRequired = computed(() => {
  const status = detail.value?.ticket.status;
  return status === "submitted" || status === "processing";
});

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
    detail.value = await fetchStaffTicketDetail(ticketId.value);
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

function can(action: TicketAction): boolean {
  return detail.value?.allowed_actions.includes(action) ?? false;
}

function goList(): void {
  void router.push({ name: "staff-tickets" });
}

async function copyPhone(): Promise<void> {
  const phone = detail.value?.ticket.contact_phone;
  if (!phone) {
    return;
  }
  if (!navigator.clipboard) {
    ElMessage.warning("当前浏览器不支持一键复制，请手动复制");
    return;
  }
  try {
    await navigator.clipboard.writeText(phone);
    ElMessage.success("电话已复制");
  } catch {
    ElMessage.error("复制失败，请手动复制");
  }
}

async function acceptTicket(): Promise<void> {
  if (!detail.value || actionLoading.value) {
    return;
  }
  try {
    await ElMessageBox.confirm("确认受理该问题并开始处理吗？", "受理问题", {
      type: "info",
      confirmButtonText: "受理",
      cancelButtonText: "取消",
    });
  } catch {
    return;
  }
  actionLoading.value = "accept";
  try {
    await submitStaffTicketEvent(ticketId.value, { event_type: "accept" });
    ElMessage.success("问题已受理");
    await loadDetail();
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, "受理失败，请刷新后重试"));
    if ([404, 409].includes(apiErrorStatus(error) ?? 0)) {
      await loadDetail();
    }
  } finally {
    actionLoading.value = null;
  }
}

function openReply(): void {
  replyContent.value = "";
  replyVisible.value = true;
}

function openClose(): void {
  closeContent.value = "";
  closeVisible.value = true;
}

async function submitReply(): Promise<void> {
  const content = replyContent.value.trim();
  if (!content) {
    ElMessage.warning("请输入回复内容");
    return;
  }
  if (content.length > 2000) {
    ElMessage.warning("回复内容不能超过 2000 个字符");
    return;
  }
  dialogSubmitting.value = true;
  try {
    await submitStaffTicketEvent(ticketId.value, { event_type: "reply", content });
    ElMessage.success("回复已提交");
    replyVisible.value = false;
    await loadDetail();
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, "回复失败，请稍后重试"));
    if ([404, 409].includes(apiErrorStatus(error) ?? 0)) {
      replyVisible.value = false;
      await loadDetail();
    }
  } finally {
    dialogSubmitting.value = false;
  }
}

async function submitClose(): Promise<void> {
  const content = closeContent.value.trim();
  if (closeRequired.value && !content) {
    ElMessage.warning("当前状态下关闭问题需要填写关闭说明");
    return;
  }
  if (content.length > 2000) {
    ElMessage.warning("关闭说明不能超过 2000 个字符");
    return;
  }
  try {
    await ElMessageBox.confirm("关闭后不能重新打开，确认关闭该问题吗？", "关闭问题", {
      type: "warning",
      confirmButtonText: "确认关闭",
      cancelButtonText: "取消",
    });
  } catch {
    return;
  }
  dialogSubmitting.value = true;
  try {
    await submitStaffTicketEvent(ticketId.value, {
      event_type: "close",
      ...(content ? { content } : {}),
    });
    ElMessage.success("问题已关闭");
    closeVisible.value = false;
    await loadDetail();
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, "关闭失败，请刷新后重试"));
    if ([404, 409].includes(apiErrorStatus(error) ?? 0)) {
      closeVisible.value = false;
      await loadDetail();
    }
  } finally {
    dialogSubmitting.value = false;
  }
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
        <h1 class="page-title">问题详情与处理</h1>
        <p v-if="detail" class="page-subtitle">单号 {{ detail.ticket.public_no }}</p>
        <p v-else class="page-subtitle">查看学生信息、处理历史并完成受理、回复或关闭。</p>
      </div>
      <div class="page-actions">
        <el-button @click="goList">返回本单位问题</el-button>
      </div>
    </header>

    <div v-if="loading" class="content-card">
      <el-skeleton animated :rows="9" />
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
      title="问题不存在或不属于本单位"
      sub-title="请确认问题编号，或返回本单位问题列表。"
    >
      <template #extra>
        <el-button type="primary" @click="goList">返回本单位问题</el-button>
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
        <h2 class="section-title">学生信息</h2>
        <el-descriptions :column="2" border>
          <el-descriptions-item label="学生">
            {{ detail.student?.display_name || "未填写" }}
          </el-descriptions-item>
          <el-descriptions-item label="学号">
            {{ detail.student?.student_no || "—" }}
          </el-descriptions-item>
          <el-descriptions-item label="预留电话">
            <span>{{ detail.ticket.contact_phone || "—" }}</span>
            <el-button
              v-if="detail.ticket.contact_phone"
              text
              type="primary"
              size="small"
              class="copy-button"
              @click="copyPhone"
            >
              复制
            </el-button>
          </el-descriptions-item>
          <el-descriptions-item label="提问时间">
            {{ formatDateTime(detail.ticket.created_at) }}
          </el-descriptions-item>
        </el-descriptions>
      </div>

      <div v-if="detail.images.length" class="content-card detail-card">
        <h2 class="section-title">问题图片</h2>
        <TicketImageGallery :ticket-id="ticketId" :images="detail.images" />
      </div>

      <div class="content-card detail-card">
        <h2 class="section-title">处理历史</h2>
        <TicketTimeline :events="detail.events" />
      </div>

      <div class="content-card detail-card">
        <h2 class="section-title">处理操作</h2>
        <div v-if="detail.allowed_actions.length" class="action-buttons">
          <el-button
            v-if="can('accept')"
            type="primary"
            :loading="actionLoading === 'accept'"
            :disabled="actionLoading !== null"
            @click="acceptTicket"
          >
            受理
          </el-button>
          <el-button
            v-if="can('reply')"
            type="success"
            :disabled="actionLoading !== null"
            @click="openReply"
          >
            回复
          </el-button>
          <el-button
            v-if="can('close')"
            type="danger"
            plain
            :disabled="actionLoading !== null"
            @click="openClose"
          >
            关闭
          </el-button>
        </div>
        <el-alert
          v-else
          title="该问题已完结，不可再操作。"
          type="info"
          :closable="false"
          show-icon
        />
        <p class="action-hint">可执行操作由后端根据当前状态返回。</p>
      </div>
    </template>

    <el-dialog
      v-model="replyVisible"
      title="回复学生"
      width="560px"
      :close-on-click-modal="false"
      :close-on-press-escape="!dialogSubmitting"
      :show-close="!dialogSubmitting"
    >
      <el-input
        v-model="replyContent"
        type="textarea"
        :rows="6"
        maxlength="2000"
        show-word-limit
        placeholder="请输入回复内容（1～2000 个字符）"
      />
      <template #footer>
        <el-button :disabled="dialogSubmitting" @click="replyVisible = false">取消</el-button>
        <el-button type="primary" :loading="dialogSubmitting" @click="submitReply">
          提交回复
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="closeVisible"
      title="关闭问题"
      width="560px"
      :close-on-click-modal="false"
      :close-on-press-escape="!dialogSubmitting"
      :show-close="!dialogSubmitting"
    >
      <p class="dialog-hint">
        {{ closeRequired ? "当前状态关闭问题需要填写关闭说明。" : "当前问题已回复，可填写完结说明或直接关闭。" }}
      </p>
      <el-input
        v-model="closeContent"
        type="textarea"
        :rows="5"
        maxlength="2000"
        show-word-limit
        :placeholder="closeRequired ? '请填写关闭说明（必填）' : '可填写完结说明（可选）'"
      />
      <template #footer>
        <el-button :disabled="dialogSubmitting" @click="closeVisible = false">取消</el-button>
        <el-button type="danger" :loading="dialogSubmitting" @click="submitClose">
          关闭问题
        </el-button>
      </template>
    </el-dialog>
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

.copy-button {
  margin-left: 8px;
}

.action-buttons {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.action-hint {
  margin: 12px 0 0;
  color: #909399;
  font-size: 12px;
}

.dialog-hint {
  margin: 0 0 12px;
  color: #606266;
  font-size: 13px;
  line-height: 1.6;
}
</style>
