<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { listAdminConsultationImages, loadProtectedImage, redactAdminImage } from '@/api/images'
import type { AdminConsultationImage, AdminConsultationImages } from '@/types/api'
import { recognizeSensitiveRegions } from '@/utils/ocr'
import { formatDateTime, REASON_MIN_LENGTH } from '@/utils/prompt'

interface MaskRegion {
  x: number
  y: number
  width: number
  height: number
}

const items = ref<AdminConsultationImages[]>([])
const total = ref(0)
const loading = ref(false)
const query = reactive({ page: 1, page_size: 20 })
const previews = ref<Record<string, string>>({})

const previewDialog = reactive({
  visible: false,
  title: '',
  url: '',
})

const maskDialog = reactive({
  visible: false,
  consultationId: 0,
  image: null as AdminConsultationImage | null,
  reason: '',
  saving: false,
  loading: false,
  error: '',
})

const canvasRef = ref<HTMLCanvasElement | null>(null)
let sourceImage: HTMLImageElement | null = null
const regions = ref<MaskRegion[]>([])
let dragging = false
let dragStart: { x: number; y: number } | null = null
let dragCurrent: { x: number; y: number } | null = null
const ocrRunning = ref(false)
const ocrMessage = ref('')
let ocrRequestId = 0

function clearPreviews(): void {
  for (const url of Object.values(previews.value)) {
    URL.revokeObjectURL(url)
  }
  previews.value = {}
}

function openPreview(title: string, url: string | undefined): void {
  if (!url) return
  previewDialog.title = title
  previewDialog.url = url
  previewDialog.visible = true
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

function releaseMaskSource(): void {
  // 预览对象 URL 由页面统一管理，这里只释放画布引用与选区状态。
  ocrRequestId += 1
  sourceImage = null
  regions.value = []
  dragging = false
  dragStart = null
  dragCurrent = null
  ocrRunning.value = false
  ocrMessage.value = ''
}

function redraw(): void {
  const canvas = canvasRef.value
  if (!canvas || !sourceImage) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  ctx.clearRect(0, 0, canvas.width, canvas.height)
  ctx.drawImage(sourceImage, 0, 0, canvas.width, canvas.height)
  for (const region of regions.value) {
    applyMosaic(ctx, region)
  }
  if (dragStart && dragCurrent) {
    const x = Math.min(dragStart.x, dragCurrent.x)
    const y = Math.min(dragStart.y, dragCurrent.y)
    const width = Math.abs(dragCurrent.x - dragStart.x)
    const height = Math.abs(dragCurrent.y - dragStart.y)
    ctx.strokeStyle = '#e6a23c'
    ctx.lineWidth = Math.max(2, Math.round(canvas.width / 400))
    ctx.setLineDash([6, 4])
    ctx.strokeRect(x, y, width, height)
    ctx.setLineDash([])
  }
}

function applyMosaic(ctx: CanvasRenderingContext2D, region: MaskRegion): void {
  const width = Math.max(1, Math.round(region.width))
  const height = Math.max(1, Math.round(region.height))
  if (width < 2 || height < 2) return
  const block = 16
  const cols = Math.max(1, Math.ceil(width / block))
  const rows = Math.max(1, Math.ceil(height / block))
  const temp = document.createElement('canvas')
  temp.width = cols
  temp.height = rows
  const tempCtx = temp.getContext('2d')
  if (!tempCtx) return
  tempCtx.imageSmoothingEnabled = true
  tempCtx.drawImage(ctx.canvas, region.x, region.y, width, height, 0, 0, cols, rows)
  ctx.imageSmoothingEnabled = false
  ctx.drawImage(temp, 0, 0, cols, rows, region.x, region.y, width, height)
  ctx.imageSmoothingEnabled = true
}

function canvasPoint(event: PointerEvent): { x: number; y: number } | null {
  const canvas = canvasRef.value
  if (!canvas) return null
  const rect = canvas.getBoundingClientRect()
  if (!rect.width || !rect.height) return null
  const x = ((event.clientX - rect.left) * canvas.width) / rect.width
  const y = ((event.clientY - rect.top) * canvas.height) / rect.height
  return {
    x: Math.max(0, Math.min(canvas.width, x)),
    y: Math.max(0, Math.min(canvas.height, y)),
  }
}

function onPointerDown(event: PointerEvent): void {
  if (maskDialog.loading || maskDialog.saving) return
  const point = canvasPoint(event)
  if (!point) return
  dragging = true
  dragStart = point
  dragCurrent = point
  try {
    canvasRef.value?.setPointerCapture(event.pointerId)
  } catch {
    // 指针捕获不可用时仍可通过普通拖动事件绘制
  }
  redraw()
}

function onPointerMove(event: PointerEvent): void {
  if (!dragging) return
  const point = canvasPoint(event)
  if (!point) return
  dragCurrent = point
  redraw()
}

function onPointerUp(event: PointerEvent): void {
  if (!dragging) return
  dragging = false
  const point = canvasPoint(event) ?? dragCurrent
  if (dragStart && point) {
    const x = Math.min(dragStart.x, point.x)
    const y = Math.min(dragStart.y, point.y)
    const width = Math.abs(point.x - dragStart.x)
    const height = Math.abs(point.y - dragStart.y)
    if (width >= 4 && height >= 4) {
      regions.value.push({ x, y, width, height })
    }
  }
  dragStart = null
  dragCurrent = null
  redraw()
}

function undoRegion(): void {
  regions.value.pop()
  redraw()
}

function clearRegions(): void {
  regions.value = []
  redraw()
}

async function runOcrAutoLocate(): Promise<void> {
  if (!sourceImage || maskDialog.loading || maskDialog.error || maskDialog.saving) return
  const image = sourceImage
  const requestId = ++ocrRequestId
  ocrRunning.value = true
  ocrMessage.value = '正在 OCR 识别图片文字并定位疑似敏感信息…'
  try {
    const outcome = await recognizeSensitiveRegions(image)
    if (requestId !== ocrRequestId || !maskDialog.visible) return
    const existing = new Set(
      regions.value.map(
        (region) =>
          `${Math.round(region.x)}:${Math.round(region.y)}:${Math.round(region.width)}:${Math.round(region.height)}`,
      ),
    )
    let added = 0
    for (const region of outcome.regions) {
      const key = `${Math.round(region.x)}:${Math.round(region.y)}:${Math.round(region.width)}:${Math.round(region.height)}`
      if (existing.has(key)) continue
      existing.add(key)
      regions.value.push(region)
      added += 1
    }
    if (outcome.regions.length === 0) {
      ocrMessage.value = 'OCR 未识别到明显敏感文字，可手动框选需要遮挡的区域'
    } else if (added > 0) {
      ocrMessage.value = `OCR 自动定位到 ${outcome.regions.length} 处疑似敏感文字（${outcome.types.join('、')}），已加入遮挡区域，可继续手动调整`
    } else {
      ocrMessage.value = `OCR 已定位的 ${outcome.regions.length} 处区域已在遮挡列表中`
    }
    redraw()
  } catch {
    if (requestId === ocrRequestId) {
      ocrMessage.value = 'OCR 自动定位失败，可手动框选需要遮挡的区域后继续'
    }
  } finally {
    if (requestId === ocrRequestId) {
      ocrRunning.value = false
    }
  }
}

async function openMask(consultationId: number, image: AdminConsultationImage): Promise<void> {
  releaseMaskSource()
  maskDialog.consultationId = consultationId
  maskDialog.image = image
  maskDialog.reason = ''
  maskDialog.error = ''
  maskDialog.saving = false
  maskDialog.loading = true
  maskDialog.visible = true
  await nextTick()
  const url = previews.value[`${image.image_id}:orig`]
  if (!url) {
    maskDialog.loading = false
    maskDialog.error = '原图加载失败，无法进行图片打码'
    return
  }
  const img = new Image()
  img.onload = () => {
    sourceImage = img
    const canvas = canvasRef.value
    if (canvas) {
      canvas.width = img.naturalWidth
      canvas.height = img.naturalHeight
      redraw()
    }
    maskDialog.loading = false
    void runOcrAutoLocate()
  }
  img.onerror = () => {
    maskDialog.loading = false
    maskDialog.error = '原图加载失败，无法进行图片打码'
  }
  img.src = url
}

function closeMask(): void {
  maskDialog.visible = false
}

function onMaskClosed(): void {
  releaseMaskSource()
}

async function submitMask(): Promise<void> {
  if (!maskDialog.image) return
  if (maskDialog.loading || maskDialog.error) return
  if (regions.value.length === 0) {
    ElMessage.warning('请先等待 OCR 自动定位或手动拖动框选需要打马赛克的区域')
    return
  }
  if (maskDialog.reason.trim().length < REASON_MIN_LENGTH) {
    ElMessage.warning(`原因至少 ${REASON_MIN_LENGTH} 个字`)
    return
  }
  const canvas = canvasRef.value
  if (!canvas) return
  maskDialog.saving = true
  canvas.toBlob((blob) => {
    if (!blob) {
      maskDialog.saving = false
      ElMessage.error('生成遮挡副本失败')
      return
    }
    if (blob.size > 1024 * 1024) {
      maskDialog.saving = false
      ElMessage.warning('遮挡副本超过 1MB，请缩小原图后重新打码')
      return
    }
    const file = new File([blob], `masked-${maskDialog.image?.image_id ?? 0}.png`, {
      type: 'image/png',
    })
    void (async () => {
      try {
        await redactAdminImage(
          maskDialog.consultationId,
          maskDialog.image?.image_id ?? 0,
          file,
          maskDialog.reason.trim(),
        )
        ElMessage.success('已生成遮挡副本并保存为公开版本，原图保持不变')
        maskDialog.visible = false
        await load()
      } catch (error) {
        ElMessage.error(toApiError(error).message)
      } finally {
        maskDialog.saving = false
      }
    })()
  }, 'image/png')
}

onMounted(load)
onUnmounted(() => {
  clearPreviews()
  releaseMaskSource()
})
</script>

<template>
  <div class="image-redaction-panel">
    <p class="muted notice">
      原图只允许提问学生本人、目标单位经办人与学校管理员查看；打开打码弹窗时系统会先通过 OCR 自动定位疑似敏感文字区域，
      管理员可继续手动框选或调整，确认后生成公开遮挡副本并替换公开版本，原图保留用于追溯。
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
              <div class="column-header">
                <span class="column-label">原图（仅授权角色可见）</span>
                <el-button
                  link
                  type="primary"
                  size="small"
                  :disabled="!previews[`${image.image_id}:orig`]"
                  @click="openPreview('查看原图', previews[`${image.image_id}:orig`])"
                >
                  查看原图
                </el-button>
              </div>
              <img
                v-if="previews[`${image.image_id}:orig`]"
                :src="previews[`${image.image_id}:orig`]"
                class="image-preview clickable"
                alt="原图"
                @click="openPreview('查看原图', previews[`${image.image_id}:orig`])"
              />
              <div v-else class="image-empty">原图预览加载中或不可用</div>
            </div>
            <div class="image-column">
              <div class="column-header">
                <span class="column-label">当前公开版本</span>
                <el-button
                  v-if="image.public_url"
                  link
                  type="primary"
                  size="small"
                  :disabled="!previews[`${image.image_id}:pub`]"
                  @click="openPreview('查看打码后的公开版本', previews[`${image.image_id}:pub`])"
                >
                  查看打码后照片
                </el-button>
              </div>
              <img
                v-if="previews[`${image.image_id}:pub`]"
                :src="previews[`${image.image_id}:pub`]"
                class="image-preview clickable"
                alt="公开遮挡副本"
                @click="openPreview('查看打码后的公开版本', previews[`${image.image_id}:pub`])"
              />
              <div v-else class="image-empty">尚未打码（公开访问暂用原图）</div>
              <div v-if="image.redacted" class="redaction-meta">
                已打码：{{ formatDateTime(image.redacted_at) }}<br />
                原因：{{ image.redaction_reason }}
              </div>
            </div>
          </div>
          <div class="image-actions">
            <el-button type="primary" size="small" @click="openMask(group.consultation_id, image)">
              {{ image.redacted ? '重新打码' : '系统内打码' }}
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

    <el-dialog v-model="previewDialog.visible" :title="previewDialog.title" width="860px">
      <div class="full-preview-wrap">
        <img :src="previewDialog.url" class="full-preview" :alt="previewDialog.title" />
      </div>
    </el-dialog>

    <el-dialog
      v-model="maskDialog.visible"
      title="图片打码（马赛克）"
      width="860px"
      :close-on-click-modal="false"
      @closed="onMaskClosed"
    >
      <p class="muted">
        OCR 会自动识别下方原图中的手机号、身份证号、学号／工号与邮箱并框出遮挡区域；你也可以按住鼠标拖动补充或调整选区。
        系统只会对遮挡区域打马赛克，确认后生成公开副本并保存为公开版本，原图保持不变。
      </p>
      <div class="mask-toolbar">
        <el-button
          size="small"
          type="primary"
          plain
          :loading="ocrRunning"
          :disabled="maskDialog.loading || !!maskDialog.error || maskDialog.saving"
          @click="runOcrAutoLocate"
        >
          OCR 自动定位
        </el-button>
        <el-button size="small" :disabled="regions.length === 0" @click="undoRegion">撤销上一处</el-button>
        <el-button size="small" :disabled="regions.length === 0" @click="clearRegions">清空遮挡</el-button>
        <span class="muted">已框选 {{ regions.length }} 处</span>
      </div>
      <div v-if="ocrRunning || ocrMessage" class="ocr-status">{{ ocrRunning ? '正在 OCR 识别…' : ocrMessage }}</div>
      <div v-if="maskDialog.loading" class="mask-loading">正在加载原图…</div>
      <el-alert v-else-if="maskDialog.error" :title="maskDialog.error" type="error" :closable="false" />
      <div v-show="!maskDialog.loading && !maskDialog.error" class="mask-canvas-wrap">
        <canvas
          ref="canvasRef"
          class="mask-canvas"
          @pointerdown="onPointerDown"
          @pointermove="onPointerMove"
          @pointerup="onPointerUp"
          @pointercancel="onPointerUp"
        />
      </div>
      <el-form label-position="top" style="margin-top: 12px">
        <el-form-item label="原因" required>
          <el-input
            v-model="maskDialog.reason"
            placeholder="至少 4 个字，会写入时间线与前后版本记录"
            maxlength="200"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="closeMask">取消</el-button>
        <el-button type="primary" :loading="maskDialog.saving" @click="submitMask">
          确认打码并更新公开版本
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

.column-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.column-label {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
}

.image-preview {
  width: 180px;
  height: 180px;
  object-fit: contain;
  background: #fff;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
}

.clickable {
  cursor: zoom-in;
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

.full-preview-wrap {
  display: flex;
  justify-content: center;
  max-height: 72vh;
  overflow: auto;
}

.full-preview {
  max-width: 100%;
  height: auto;
  border: 1px solid #e4e7ed;
  border-radius: 4px;
}

.mask-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.mask-canvas-wrap {
  display: flex;
  justify-content: center;
  max-height: 55vh;
  overflow: auto;
  background: #f5f7fa;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  padding: 8px;
}

.ocr-status {
  margin: -2px 0 10px;
  color: #606266;
  font-size: 12px;
  line-height: 1.5;
}

.mask-canvas {
  display: block;
  max-width: 100%;
  height: auto;
  cursor: crosshair;
  touch-action: none;
  user-select: none;
}

.mask-loading {
  padding: 80px 0;
  text-align: center;
  color: #909399;
}

.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
