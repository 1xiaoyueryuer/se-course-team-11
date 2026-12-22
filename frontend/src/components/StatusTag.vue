<script lang="ts">
import type { TicketStatus } from "@/types/api";

export const TICKET_STATUS_OPTIONS: { label: string; value: TicketStatus }[] = [
  { label: "已提交", value: "submitted" },
  { label: "处理中", value: "processing" },
  { label: "已回复", value: "replied" },
  { label: "已完结", value: "closed" },
];

const STATUS_LABELS: Record<TicketStatus, string> = {
  submitted: "已提交",
  processing: "处理中",
  replied: "已回复",
  closed: "已完结",
};

const STATUS_TAG_TYPES: Record<
  TicketStatus,
  "primary" | "success" | "info" | "warning" | "danger"
> = {
  submitted: "info",
  processing: "warning",
  replied: "success",
  closed: "info",
};

export function ticketStatusLabel(status: TicketStatus): string {
  return STATUS_LABELS[status] ?? status;
}

export function ticketStatusTagType(
  status: TicketStatus,
): "primary" | "success" | "info" | "warning" | "danger" {
  return STATUS_TAG_TYPES[status] ?? "info";
}
</script>

<script setup lang="ts">
defineProps<{
  status: TicketStatus;
  label?: string;
}>();
</script>

<template>
  <el-tag :type="ticketStatusTagType(status)" effect="light" round>
    {{ label || ticketStatusLabel(status) }}
  </el-tag>
</template>
