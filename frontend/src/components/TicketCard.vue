<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { ElMessage } from "element-plus";

import StatusTag from "@/components/StatusTag.vue";
import type { TicketCardData } from "@/types/api";
import { displayStudentName, formatDateTime } from "@/utils/format";

const props = withDefaults(
  defineProps<{
    ticket: TicketCardData;
    to?: string;
    showStudent?: boolean;
    showImageCount?: boolean;
    showContactPhone?: boolean;
    sourceLabel?: string;
    statusLabel?: string;
    createdLabel?: string;
  }>(),
  {
    to: "",
    showStudent: false,
    showImageCount: false,
    showContactPhone: false,
    sourceLabel: "",
    statusLabel: "",
    createdLabel: "提交",
  },
);

const emit = defineEmits<{ (e: "open"): void }>();

// 直接写 props.createdLabel 会被模板编译器按默认值折叠，故经 computed 取值。
const timesLabel = computed(() => props.createdLabel || "提交");

const router = useRouter();

function go(): void {
  if (props.to) {
    void router.push(props.to);
    return;
  }
  emit("open");
}

async function copyPhone(): Promise<void> {
  if (!props.ticket.contact_phone) {
    return;
  }
  if (!navigator.clipboard) {
    ElMessage.warning("当前浏览器不支持一键复制，请手动复制");
    return;
  }
  try {
    await navigator.clipboard.writeText(props.ticket.contact_phone);
    ElMessage.success("电话已复制");
  } catch {
    ElMessage.error("复制失败，请手动复制");
  }
}
</script>

<template>
  <article
    class="ticket-card"
    role="link"
    tabindex="0"
    @click="go"
    @keydown.enter="go"
  >
    <div class="card-top">
      <div class="card-labels">
        <span v-if="props.sourceLabel" class="source-label">{{ props.sourceLabel }}</span>
        <span v-if="ticket.public_no" class="public-no">{{ ticket.public_no }}</span>
      </div>
      <StatusTag :status="ticket.status" :label="props.statusLabel || undefined" />
    </div>

    <div class="meta">
      <span v-if="ticket.unit">{{ ticket.unit.name }}</span>
      <span v-if="props.showStudent && ticket.student">
        提问人：{{ displayStudentName(ticket.student) }}
      </span>
      <span v-if="props.showImageCount && ticket.image_count !== undefined">
        图片 {{ ticket.image_count }} 张
      </span>
    </div>

    <p class="excerpt">{{ ticket.content_excerpt }}</p>

    <div class="footer">
      <div class="times">
        <span>{{ timesLabel }} {{ formatDateTime(ticket.created_at) }}</span>
        <span v-if="ticket.last_event_at">
          最近进展 {{ formatDateTime(ticket.last_event_at) }}
        </span>
      </div>
      <div class="actions">
        <el-button
          v-if="props.showContactPhone && ticket.contact_phone"
          size="small"
          text
          @click.stop="copyPhone"
        >
          复制电话 {{ ticket.contact_phone }}
        </el-button>
        <el-button size="small" type="primary" text @click.stop="go">
          查看详情
        </el-button>
      </div>
    </div>
  </article>
</template>

<style scoped>
.ticket-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 18px 20px;
  background: #ffffff;
  border: 1px solid #e4e7ed;
  border-radius: 12px;
  cursor: pointer;
  transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.ticket-card:hover,
.ticket-card:focus-visible {
  border-color: #a0cfff;
  box-shadow: 0 8px 22px rgba(64, 158, 255, 0.12);
  outline: none;
  transform: translateY(-1px);
}

.card-top,
.meta,
.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.public-no {
  color: #303133;
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.card-labels {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.source-label {
  padding: 2px 8px;
  border-radius: 999px;
  background: #ecf5ff;
  color: #409eff;
  font-size: 12px;
  line-height: 1.5;
}

.meta {
  justify-content: flex-start;
  color: #909399;
  font-size: 13px;
}

.excerpt {
  margin: 0;
  color: #606266;
  font-size: 15px;
  line-height: 1.75;
  min-height: 52px;
  overflow-wrap: anywhere;
}

.footer {
  align-items: flex-end;
}

.times {
  display: flex;
  flex-direction: column;
  gap: 4px;
  color: #909399;
  font-size: 12px;
}

.actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
</style>
