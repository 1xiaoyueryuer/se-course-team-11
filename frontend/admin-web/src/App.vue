<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'

let observer: MutationObserver | null = null

// Element Plus 分页器的每页条数下拉未透传 aria-label，这里统一补齐可访问名称。
function labelPaginationControls(): void {
  document
    .querySelectorAll('.el-pagination__sizes .el-select__input')
    .forEach((element) => {
      if (!element.hasAttribute('aria-label')) {
        element.setAttribute('aria-label', '每页条数')
      }
    })
}

onMounted(() => {
  labelPaginationControls()
  observer = new MutationObserver(labelPaginationControls)
  observer.observe(document.body, { childList: true, subtree: true })
})

onUnmounted(() => {
  observer?.disconnect()
})
</script>

<template>
  <router-view />
</template>

<style>
:root {
  --el-color-primary: #2563eb;
  --el-color-primary-dark-2: #1d4ed8;
  --el-color-success: #166534;
  --el-color-success-light-3: #14532d;
  --el-color-success-dark-2: #14532d;
  --el-color-warning: #b45309;
  --el-color-warning-light-3: #92400e;
  --el-color-warning-dark-2: #92400e;
  --el-color-danger: #b91c1c;
  --el-color-danger-light-3: #991b1b;
  --el-color-danger-dark-2: #991b1b;
  --el-color-info: #4b5563;
  --el-color-info-light-3: #374151;
  --el-color-info-dark-2: #374151;
  --el-text-color-secondary: #606266;
  --el-text-color-placeholder: #6b7280;
  --el-table-header-text-color: #606266;
}

body {
  margin: 0;
  min-width: 320px;
  background: #f5f7fa;
  font-family: 'Microsoft YaHei', 'PingFang SC', system-ui, sans-serif;
  color: #303133;
}

.page-card {
  background: #fff;
  border-radius: 6px;
  padding: 16px 20px;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  margin-bottom: 12px;
}

.toolbar .spacer {
  flex: 1;
}

.muted {
  color: #606266;
  font-size: 12px;
}

a:focus-visible,
button:focus-visible,
input:focus-visible,
textarea:focus-visible,
select:focus-visible,
[tabindex]:focus-visible {
  outline: 3px solid #1d4ed8;
  outline-offset: 2px;
}

@media (max-width: 800px) {
  .el-main {
    padding: 12px !important;
  }

  .page-card {
    padding: 12px;
  }

  .toolbar .el-select,
  .toolbar .el-input {
    width: 100% !important;
    max-width: 100%;
  }

  .toolbar .spacer {
    display: none;
  }

  .el-dialog {
    width: calc(100vw - 24px) !important;
    margin-top: 6vh !important;
  }

  .el-message-box {
    width: calc(100vw - 24px) !important;
    max-width: calc(100vw - 24px);
  }
}
</style>
