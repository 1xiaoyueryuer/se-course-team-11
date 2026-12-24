<script setup lang="ts">
/** 我要咨询：转人工只预填正文，不预选主题/单位、不自动提交。 */

import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'

const route = useRoute()
const content = ref('')

onMounted(() => {
  const prefill = route.query.prefill
  if (typeof prefill === 'string') {
    content.value = prefill.slice(0, 1000)
  }
})

function submit() {
  // 本端（F06）只负责预填正文；正式提交由咨询模块（F03）提供，这里先提示。
  ElMessage.info('咨询提交功能由咨询模块提供，当前环境暂未开放提交。')
}
</script>

<template>
  <div style="padding:24px;overflow-y:auto;height:100%;box-sizing:border-box">
    <h2 style="margin:0 0 8px">我要咨询</h2>
    <p class="muted">
      若智能问答未能解决你的问题，可在此填写咨询内容。提交由咨询模块处理；本页仅预填正文，不会自动选择单位或自动提交。
    </p>
    <el-form label-position="top" style="max-width:720px">
      <el-form-item label="咨询内容（最多 1000 字）">
        <el-input v-model="content" type="textarea" :rows="8" maxlength="1000" show-word-limit
                  placeholder="请描述你要咨询的问题…" />
      </el-form-item>
      <el-button type="primary" @click="submit">提交咨询</el-button>
    </el-form>
  </div>
</template>