<script setup lang="ts">
import { onUnmounted, ref, watch } from 'vue'

import { http } from '@/api/client'

defineOptions({ inheritAttrs: false })

const props = defineProps<{ src?: string | null }>()
const objectUrl = ref('')
let currentUrl = ''

function cleanup(): void {
  if (currentUrl) {
    URL.revokeObjectURL(currentUrl)
    currentUrl = ''
  }
  objectUrl.value = ''
}

async function load(): Promise<void> {
  cleanup()
  if (!props.src) return
  try {
    const { data } = await http.get<Blob>(props.src, { responseType: 'blob' })
    currentUrl = URL.createObjectURL(data)
    objectUrl.value = currentUrl
  } catch {
    cleanup()
  }
}

watch(() => props.src, load, { immediate: true })
onUnmounted(cleanup)
</script>

<template>
  <el-image v-if="objectUrl" :src="objectUrl" v-bind="$attrs" />
</template>
