<script setup lang="ts">
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { listAdminConsultationImages, loadProtectedImage, redactAdminImage } from '@/api/images'
import type { AdminConsultationImage, AdminConsultationImages } from '@/types/api'
import { formatDateTime, REASON_MIN_LENGTH } from '@/utils/prompt'

const items = ref<AdminConsultationImages[]>([])
const total = ref(0)
const loading = ref(false)
const query = reactive({ page: 1, page_size: 20 })
const previews = ref<Record<string, string>>({})
const fileInput = ref<HTMLInputElement | null>(null)

const dialog = reactive({
  visible: false,
  consultationId: 0,
  image: null as AdminConsultationImage | null,
  file: null as File | null,
  preview: '',
  reason: '',
  saving: false,
})

function clearPreviews(): void {
  for (const url of Object.values(previews.value)) {
    URL.revokeObjectURL(url)
  }
  previews.value = {}
}

function cleanupDialogPreview(): void {
  if (dialog.preview) {
    URL.revokeObjectURL(dialog.preview)
    dialog.preview = ''
  }
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const page = await listAdminConsultationImages({
      page: query.page,
      page_size: query.page_size,
    })
    items.value = page.items
    total.value = page.total
    clearPreviews()
    const next: Record<string, string> = {}
    for (const group of page.items) {
      for (const image of group.images) {
        try {
          const blob = await loadProtectedImage(image.url)
          next[`${image.image_id}:orig`] = URL.createObjectURL(blob)
        } catch {
          // 预览加载失败不影响打码操作与列表展示
        }
        if (image.public_url) {
          try {
            const blob = await loadProtectedImage(image.public_url)
            next[`${image.image_id}:pub`] = URL.createObjectURL(blob)
          } catch {
            // 同上
          }
        }
      }
    }
    previews.value = next
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    loading.value = false
  }
}

function openRedact(consultationId: number, image: AdminConsultationImage): void {
  cleanupDialogPreview()
  dialog.consultationId = consultationId
  dialog.image = image
  dialog.file = null
  dialog.reason = ''
  dialog.visible = true
}

function chooseFile(): void {
  fileInput.value?.click()
}

function onFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  cleanupDialogPreview()
  input.value = ''
  if (!file) {
    dialog.file = null
    return
  }
  if (!['image/jpeg', 'image/png'].includes(file.type)) {
    ElMessage.warning('只支持 JPG／PNG 图片')
    dialog.file = null
    return
  }
  if (file.size > 2 * 1024 * 1024) {
    ElMessage.warning('图片不能超过 2MB')
    dialog.file = null
    return
  }
  dialog.file = file
  dialog.preview = URL.createObjectURL(file)
}

async function submitRedact(): Promise<void> {
  if (!dialog.image) return
  if (!dialog.file) {
    ElMessage.warning('请选择遮挡后的公开图片副本')
    return
  }
  if (dialog.reason.trim().length < REASON_MIN_LENGTH) {
    ElMessage.warning(`原因至少 ${REASON_MIN_LENGTH} 个字`)
    return
  }
  dialog.saving = true
  try {
    await redactAdminImage(
      dialog.consultationId,
      dialog.image.image_id,
      dialog.file,
      dialog.reason.trim(),
    )
    ElMessage.success('已保存公开遮挡副本，原图保持不变')
    dialog.visible = false
    await load()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    dialog.saving = false
  }
}

function onDialogClosed(): void {
  cleanupDialogPreview()
}

onMounted(load)
onUnmounted(() => {
  clearPreviews()
  cleanupDialogPreview()
})
</script>

<template>
  <div class="page-card">
    <h2>图片打码</h2>
    <p class="muted notice">
      原图只允许提问学生本人、目标单位经办人与学校管理员查看；管理员上传遮挡后的公开副本后，
      公开大厅只会返回公开副本，原图保留用于追溯。
    </p>

    <div class="toolbar">
      <span class="muted">共 {{ total }} 条已办结公开咨询包含图片</span>
      <div class="spacer" />
      <el-button @click="load">刷新</el-button>
    </div>

    <el-empty
      v-if="!loading && items.length === 0"
      description="暂无包含图片的已办结公开咨询"
    />

    <el-card
      v-for="group in items"
      :key="group.consultation_id"
      shadow="never"
      style="margin-bottom: 16px"
    >
      <template #header>
        <div class="group-header">
          <strong>#{{ group.consultation_id }} {{ group.topic_name }} · {{ group.unit_name }}</strong>
          <span class="muted">办结时间：{{ formatDateTime(group.closed_at) }}</span>
        </div>
      </template>

      <div class="image-grid">
        <div v-for="image in group.images" :key="image.image_id" class="image-item">
          <div class="image-columns">
            <div class="image-column">
              <div class="column-label">原图（仅授权角色可见）</div>
              <img
                v-if="previews[`${image.image_id}:orig`]"
                :src="previews[`${image.image_id}:orig`]"
                class="image-preview"
                alt="原图"
              />
              <div v-else class="image-empty">原图预览加载中或不可用</div>
            </div>
            <div class="image-column">
              <div class="column-label">当前公开版本</div>
              <img
                v-if="previews[`${image.image_id}:pub`]"
                :src="previews[`${image.image_id}:pub`]"
                class="image-preview"
                alt="公开遮挡副本"
              />
              <div v-else class="image-empty">尚未打码（公开访问暂用原图）</div>
              <div v-if="image.redacted" class="redaction-meta">
                已打码：{{ formatDateTime(image.redacted_at) }}<br />
                原因：{{ image.redaction_reason }}
              </div>
            </div>
          </div>
          <div class="image-actions">
            <el-button type="primary" size="small" @click="openRedact(group.consultation_id, image)">
              {{ image.redacted ? '重新上传遮挡副本' : '上传遮挡副本' }}
            </el-button>
          </div>
        </div>
      </div>
    </el-card>

    <el-pagination
      v-if="total > query.page_size"
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      :current-page="query.page"
      :page-size="query.page_size"
      @current-change="
        (page: number) => {
          query.page = page
          void load()
        }
      "
    />

    <el-dialog
      v-model="dialog.visible"
      title="上传遮挡后的公开副本"
      width="560px"
      @closed="onDialogClosed"
    >
      <p class="muted">
        原图不会被覆盖；上传的遮挡副本将作为公开版本，旧公开副本链接立即失效，并记录操作者、原因与前后值。
      </p>
      <input
        ref="fileInput"
        type="file"
        accept="image/png,image/jpeg"
        style="display: none"
        @change="onFileChange"
      />
      <el-button @click="chooseFile">选择遮挡后的图片</el-button>
      <span v-if="dialog.file" class="muted file-name">{{ dialog.file.name }}</span>
      <div v-if="dialog.preview" class="selected-preview">
        <img :src="dialog.preview" class="image-preview" alt="遮挡副本预览" />
      </div>
      <el-form label-position="top" style="margin-top: 12px">
        <el-form-item label="原因" required>
          <el-input
            v-model="dialog.reason"
            placeholder="至少 4 个字，会写入时间线与前后版本记录"
            maxlength="200"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="dialog.saving" @click="submitRedact">
          确认上传并作为公开版本
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.notice {
  margin: 0 0 12px;
  line-height: 1.6;
}

.group-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.image-grid {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.image-item {
  padding: 12px;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  background: #fafafa;
}

.image-columns {
  display: flex;
  gap: 24px;
  flex-wrap: wrap;
}

.image-column {
  min-width: 200px;
}

.column-label {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 8px;
}

.image-preview {
  width: 180px;
  height: 180px;
  object-fit: contain;
  background: #fff;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
}

.image-empty {
  width: 180px;
  height: 180px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px;
  box-sizing: border-box;
  text-align: center;
  color: #909399;
  font-size: 12px;
  background: #fff;
  border: 1px dashed #dcdfe6;
  border-radius: 6px;
}

.image-actions {
  margin-top: 10px;
}

.redaction-meta {
  margin-top: 8px;
  color: #606266;
  font-size: 12px;
  line-height: 1.6;
}

.file-name {
  margin-left: 10px;
}

.selected-preview {
  margin-top: 12px;
}

.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
