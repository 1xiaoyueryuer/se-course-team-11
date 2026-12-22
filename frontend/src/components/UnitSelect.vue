<script setup lang="ts">
import { computed } from "vue";

import type { Unit } from "@/types/api";

const props = withDefaults(
  defineProps<{
    modelValue: number | null;
    units: Unit[];
    placeholder?: string;
    clearable?: boolean;
    disabled?: boolean;
    loading?: boolean;
  }>(),
  {
    placeholder: "请选择单位",
    clearable: false,
    disabled: false,
    loading: false,
  },
);

const emit = defineEmits<{
  "update:modelValue": [value: number | null];
}>();

const groups = computed(() =>
  [
    {
      label: "职能部门",
      options: props.units.filter((unit) => unit.unit_type === "department"),
    },
    {
      label: "学院",
      options: props.units.filter((unit) => unit.unit_type === "college"),
    },
  ].filter((group) => group.options.length > 0),
);

function handleUpdate(value: number | null | undefined): void {
  emit("update:modelValue", value ?? null);
}
</script>

<template>
  <el-select
    :model-value="props.modelValue"
    class="unit-select"
    filterable
    :clearable="props.clearable"
    :disabled="props.disabled"
    :loading="props.loading"
    :placeholder="props.placeholder"
    @update:model-value="handleUpdate"
  >
    <el-option-group
      v-for="group in groups"
      :key="group.label"
      :label="group.label"
    >
      <el-option
        v-for="unit in group.options"
        :key="unit.id"
        :label="unit.name"
        :value="unit.id"
      />
    </el-option-group>
  </el-select>
</template>

<style scoped>
.unit-select {
  width: 100%;
}
</style>
