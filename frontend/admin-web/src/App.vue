<script setup lang="ts"></script>

<template>
  <router-view />
</template>

<style>
body {
  margin: 0;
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
  color: #909399;
  font-size: 12px;
}
</style>
