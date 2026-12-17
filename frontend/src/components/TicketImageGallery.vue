<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";

import { fetchTicketImage } from "@/api/tickets";
import { apiErrorMessage } from "@/api/client";
import type { TicketImage } from "@/types/api";
import { formatFileSize } from "@/utils/format";

const props = defineProps<{
  ticketId: number;
  images: TicketImage[];
}>();

const loading = ref(false);
const errorMessage = ref("");
const imageUrls = ref<Record<number, string>>({});
let objectUrls: string[] = [];
let requestSequence = 0;

const previewUrls = computed(() =>
  props.images
    .map((image) => imageUrls.value[image.id])
    .filter((url): url is string => Boolean(url)),
);

function cleanupObjectUrls(): void {
  objectUrls.forEach((url) => URL.revokeObjectURL(url));
  objectUrls = [];
  imageUrls.value = {};
}

async function loadImages(): Promise<void> {
  requestSequence += 1;
  const currentRequest = requestSequence;

  cleanupObjectUrls();
  errorMessage.value = "";
  if (!props.images.length) {
    loading.value = false;
    return;
  }

  loading.value = true;
  try {
    const results = await Promise.all(
      props.images.map(async (image) => ({
        id: image.id,
        blob: await fetchTicketImage(props.ticketId, image.id),
      })),
    );
    if (currentRequest !== requestSequence) {
      return;
    }
    const nextUrls: Record<number, string> = {};
    results.forEach((result) => {
      const url = URL.createObjectURL(result.blob);
      objectUrls.push(url);
      nextUrls[result.id] = url;
    });
    imageUrls.value = nextUrls;
  } catch (error) {
    if (currentRequest === requestSequence) {
      errorMessage.value = apiErrorMessage(error, "图片加载失败");
    }
  } finally {
    if (currentRequest === requestSequence) {
      loading.value = false;
    }
  }
}

watch(
  () => [props.ticketId, props.images.map((image) => image.id).join(",")].join("|"),
  () => {
    void loadImages();
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  requestSequence += 1;
  cleanupObjectUrls();
});
</script>

<template>
  <div v-if="images.length" class="image-gallery">
    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="warning"
      :closable="false"
      show-icon
    >
      <el-button size="small" text type="primary" @click="loadImages">重试</el-button>
    </el-alert>
    <div v-else-if="loading" class="image-loading">
      <el-skeleton animated :count="images.length" :throttle="100">
        <template #template>
          <el-skeleton-item variant="image" style="width: 152px; height: 116px; border-radius: 8px" />
        </template>
      </el-skeleton>
    </div>
    <div v-else class="image-grid">
      <figure v-for="(image, index) in images" :key="image.id" class="image-item">
        <el-image
          :src="imageUrls[image.id]"
          :preview-src-list="previewUrls"
          :initial-index="index"
          :alt="image.original_name"
          fit="cover"
          preview-teleported
          class="gallery-image"
        />
        <figcaption :title="image.original_name">
          {{ image.original_name }} · {{ formatFileSize(image.byte_size) }}
        </figcaption>
      </figure>
    </div>
  </div>
</template>

<style scoped>
.image-gallery {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.image-loading {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}

.image-grid {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}

.image-item {
  width: 164px;
  margin: 0;
}

.gallery-image {
  display: block;
  width: 164px;
  height: 122px;
  border-radius: 8px;
  background: #f5f7fa;
}

.image-item figcaption {
  margin-top: 6px;
  overflow: hidden;
  color: #909399;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
