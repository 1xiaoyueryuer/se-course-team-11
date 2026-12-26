<script setup lang="ts"></script>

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
  color: #172033;
  background: #f3f6fb;
  font-family: 'Microsoft YaHei', 'PingFang SC', system-ui, sans-serif;
  font-synthesis: none;
  text-rendering: optimizeLegibility;
}

* {
  box-sizing: border-box;
}

body {
  margin: 0;
  min-width: 320px;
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
</style>
