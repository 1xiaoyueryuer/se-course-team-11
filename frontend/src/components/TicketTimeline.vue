<script setup lang="ts">
import StatusTag from "@/components/StatusTag.vue";
import type { TicketEvent, TicketEventType } from "@/types/api";
import { formatDateTime } from "@/utils/format";

defineProps<{
  events: TicketEvent[];
}>();

const EVENT_LABELS: Record<TicketEventType, string> = {
  submit: "提交问题",
  accept: "受理问题",
  reply: "单位回复",
  close: "关闭问题",
};

function eventLabel(eventType: TicketEventType): string {
  return EVENT_LABELS[eventType] ?? eventType;
}

function eventTagType(eventType: TicketEventType): "primary" | "success" | "info" | "warning" | "danger" {
  switch (eventType) {
    case "submit":
      return "primary";
    case "accept":
      return "warning";
    case "reply":
      return "success";
    case "close":
      return "info";
    default:
      return "info";
  }
}
</script>

<template>
  <el-timeline v-if="events.length" class="ticket-timeline">
    <el-timeline-item
      v-for="event in events"
      :key="event.id"
      :type="eventTagType(event.event_type)"
      :timestamp="formatDateTime(event.created_at)"
      placement="top"
    >
      <div class="event-head">
        <strong>{{ eventLabel(event.event_type) }}</strong>
        <StatusTag :status="event.status_after" />
      </div>
      <p v-if="event.content" class="event-content">{{ event.content }}</p>
      <div class="event-meta">相关单位：{{ event.actor_unit.name }}</div>
    </el-timeline-item>
  </el-timeline>
  <el-empty v-else description="暂无处理进度" :image-size="72" />
</template>

<style scoped>
.ticket-timeline {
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
