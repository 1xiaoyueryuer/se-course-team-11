<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter, useRoute } from 'vue-router'

import { newIdempotencyKey, toApiError } from '@/api/client'
import { createConsultation, uploadImage } from '@/api/consultation'
import { fetchTopics, fetchTopicUnits, fetchUnits } from '@/api/directory'
import { useAuthStore } from '@/stores/auth'
import type { ConsultationType, Topic, Unit, Visibility } from '@/types/api'
import { compressImage, ImageCompressError } from '@/utils/image'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const TYPE_LABELS: Record<ConsultationType, string> = {
  consultation: '事务咨询',
  suggestion: '意见建议',
  complaint: '投诉举报',
  repair: '报修建议',
}

const type = ref<ConsultationType>('consultation')
const topicId = ref<number | null>(null)
const unitId = ref<number | null>(null)
const content = ref('')
const visibility = ref<Visibility>('public')
const identityVisibleToUnit = ref(false)
const identityVisibleToStudents = ref(false)
const phoneIncluded = ref(false)
const confirmVisibility = ref(false)

const topics = ref<Topic[]>([])
const units = ref<Unit[]>([])
const availableUnits = ref<Unit[]>([])
const unitsLoading = ref(false)
const unitsError = ref('')
const imageIds = ref<number[]>([])
const imageUrls = ref<string[]>([])
const uploading = ref(false)
const submitting = ref(false)
const errorMessage = ref('')
const fieldErrors = ref<Record<string, string>>({})

const contentLength = computed(() => content.value.length)
const hasPhone = computed(() => auth.user?.has_phone === true)
const unitPlaceholder = computed(() => {
  if (!topicId.value) return '请先选择主题'
  if (unitsLoading.value) return '正在加载可受理单位…'
  if (unitsError.value) return '可受理单位加载失败'
  if (availableUnits.value.length === 0) return '该主题暂无可受理单位'
  return '选择受理单位'
})

onMounted(async () => {
  // 从智能问答转人工过来时，预填咨询内容（只预填正文，不自动选择主题/单位）
  const prefilled = route.query.content
  if (typeof prefilled === 'string' && prefilled.trim()) {
    content.value = prefilled.slice(0, 1000)
  }
  try {
    const [topicPage, unitPage] = await Promise.all([
      fetchTopics(),
      fetchUnits(),
    ])
    topics.value = topicPage.items.filter((item) => item.is_active)
    units.value = unitPage.items.filter((item) => item.is_active)
  } catch (error) {
    errorMessage.value = toApiError(error).message
  }
})

async function handleTopicChange(value: number | null): Promise<void> {
  unitId.value = null
  availableUnits.value = []
  unitsError.value = ''
  if (!value) {
    unitsLoading.value = false
    return
  }
  unitsLoading.value = true
  try {
    const page = await fetchTopicUnits({ topic_id: value, page_size: 100 })
    if (topicId.value !== value) return
    const allowedUnitIds = new Set(
      page.items.filter((item) => item.is_active).map((item) => item.unit_id),
    )
    availableUnits.value = units.value.filter((unit) => allowedUnitIds.has(unit.id))
  } catch (error) {
    if (topicId.value === value) {
      unitsError.value = toApiError(error).message
    }
  } finally {
    if (topicId.value === value) {
      unitsLoading.value = false
    }
  }
}

async function handleUpload(file: File): Promise<void> {
  uploading.value = true
  errorMessage.value = ''
  try {
    if (!['image/jpeg', 'image/png'].includes(file.type)) {
      ElMessage.error('仅支持 JPG／PNG 图片')
      return
    }
    if (imageIds.value.length >= 3) {
      ElMessage.error('最多上传 3 张图片')
      return
    }
    const { file: ready, compressed } = await compressImage(file)
    if (compressed) {
      ElMessage.info(`原图过大，已自动压缩至 ${(ready.size / 1024).toFixed(0)} KB`)
    }
    const result = await uploadImage(ready)
    imageIds.value.push(result.image_id)
    if (result.url) {
      imageUrls.value.push(result.url)
    }
  } catch (error) {
    ElMessage.error(
      error instanceof ImageCompressError ? error.message : toApiError(error).message,
    )
  } finally {
    uploading.value = false
  }
}

function removeImage(index: number): void {
  imageIds.value.splice(index, 1)
  imageUrls.value.splice(index, 1)
}

function handleUploadChange(uploadFile: { raw?: File }): void {
  if (uploadFile.raw) {
    void handleUpload(uploadFile.raw)
  }
}

async function submit(): Promise<void> {
  errorMessage.value = ''
  fieldErrors.value = {}
  if (!topicId.value) {
    ElMessage.error('请选择主题')
    return
  }
  if (!unitId.value) {
    ElMessage.error('请选择受理单位')
    return
  }
  if (!confirmVisibility.value) {
    errorMessage.value = '请先勾选「确认公开范围」，确认后才会提交'
    return
  }
  submitting.value = true
  const idempotencyKey = newIdempotencyKey()
  try {
    const created = await createConsultation(
      {
        type: type.value,
        topic_id: topicId.value,
        unit_id: unitId.value,
        content: content.value,
        image_ids: imageIds.value,
        visibility: visibility.value,
        identity_visible_to_unit: identityVisibleToUnit.value,
        identity_visible_to_students: identityVisibleToStudents.value,
        phone_included: phoneIncluded.value,
        confirm_visibility: true,
      },
      idempotencyKey,
    )
    ElMessage.success('咨询已提交')
    await router.replace({ name: 'mine-detail', params: { id: created.consultation_id } })
  } catch (error) {
    const apiError = toApiError(error)
    errorMessage.value = apiError.message
    fieldErrors.value = apiError.fieldErrors
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="page-card" style="max-width: 760px; margin: 0 auto">
    <h2>发起咨询</h2>
    <el-form label-position="top">
      <el-form-item label="类型">
        <el-radio-group v-model="type">
          <el-radio-button v-for="(label, key) in TYPE_LABELS" :key="key" :value="key">
            {{ label }}
          </el-radio-button>
        </el-radio-group>
      </el-form-item>

      <el-form-item label="主题" :error="fieldErrors.topic_id">
        <el-select
          v-model="topicId"
          filterable
          placeholder="选择主题"
          style="width: 100%"
          @change="handleTopicChange"
        >
          <el-option
            v-for="topic in topics"
            :key="topic.id"
            :label="`${topic.code}｜${topic.name}`"
            :value="topic.id"
          />
        </el-select>
      </el-form-item>

      <el-form-item label="受理单位" :error="fieldErrors.unit_id">
        <el-select
          v-model="unitId"
          filterable
          :disabled="!topicId || unitsLoading"
          :loading="unitsLoading"
          :placeholder="unitPlaceholder"
          style="width: 100%"
        >
          <el-option
            v-for="unit in availableUnits"
            :key="unit.id"
            :label="unit.name"
            :value="unit.id"
          />
        </el-select>
        <div
          v-if="topicId && !unitsLoading && !unitsError && availableUnits.length === 0"
          class="muted"
        >
          该主题暂未配置可受理单位，请联系学校管理员维护主题—单位关联。
        </div>
        <div v-if="unitsError" class="field-error">{{ unitsError }}</div>
      </el-form-item>

      <el-form-item label="正文（10—1000 字）" :error="fieldErrors.content">
        <el-input
          v-model="content"
          type="textarea"
          :rows="6"
          maxlength="1000"
          show-word-limit
          placeholder="请说明问题、期望的答复与补充信息"
        />
        <div class="muted">已输入 {{ contentLength }} 字</div>
      </el-form-item>

      <el-form-item
        label="图片（最多 3 张，JPG／PNG，过大自动压缩至 ≤1MB）"
        :error="fieldErrors.image_ids"
      >
        <div class="image-row">
          <div v-for="(url, index) in imageUrls" :key="index" class="image-item">
            <img v-if="url" :src="url" alt="附件" class="thumb" />
            <el-button link type="danger" @click="removeImage(index)">移除</el-button>
          </div>
          <el-upload
            :auto-upload="false"
            :show-file-list="false"
            accept="image/jpeg,image/png"
            :on-change="handleUploadChange"
          >
            <el-button :loading="uploading" :disabled="imageIds.length >= 3">
              上传图片
            </el-button>
          </el-upload>
        </div>
      </el-form-item>

      <el-form-item label="公开范围">
        <div class="visibility-options">
          <el-radio-group v-model="visibility">
            <el-radio value="public">公开</el-radio>
            <el-radio value="restricted">仅限受理单位</el-radio>
          </el-radio-group>
          <el-popover placement="top-end" title="公开范围说明" :width="320" trigger="click">
            <template #reference>
              <el-button link type="primary" aria-label="查看公开范围说明">查看说明</el-button>
            </template>
            <p class="visibility-help-content">
              公开咨询办结后将进入公开大厅；默认隐藏姓名、学号与电话，仅当你勾选下方实名选项时公开姓名。
            </p>
          </el-popover>
        </div>
      </el-form-item>

      <el-form-item>
        <el-checkbox v-model="identityVisibleToUnit">
          向受理单位展示我的真实身份（姓名、学号、学院）
        </el-checkbox>
      </el-form-item>

      <el-form-item>
        <el-checkbox v-model="identityVisibleToStudents">
          对其他学生实名显示姓名（仅姓名，不显示学号与电话）
        </el-checkbox>
        <div class="muted">
          默认对其他学生匿名；该选项与是否向受理单位展示身份相互独立，提交后不能自行变更。
        </div>
      </el-form-item>

      <el-form-item v-if="hasPhone">
        <el-checkbox v-model="phoneIncluded">允许受理单位查看并联系我的预留电话</el-checkbox>
      </el-form-item>
      <el-alert
        v-else
        title="当前账号未绑定预留电话，提交后受理单位无法电话联系你。"
        type="info"
        :closable="false"
        style="margin-bottom: 16px"
      />

      <el-form-item :error="fieldErrors.confirm_visibility">
        <el-checkbox v-model="confirmVisibility">
          我已确认公开范围：公开咨询办结后可能进入公开大厅，内容经过脱敏。
        </el-checkbox>
      </el-form-item>

      <el-alert
        v-if="errorMessage"
        :title="errorMessage"
        type="error"
        :closable="false"
        style="margin-bottom: 16px"
      />

      <el-button type="primary" :loading="submitting" @click="submit">提交</el-button>
    </el-form>
  </div>
</template>

<style scoped>
.visibility-options {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}

.visibility-help-content {
  margin: 0;
  line-height: 1.6;
}

.field-error {
  margin-top: 4px;
  color: #f56c6c;
  font-size: 12px;
  line-height: 1.5;
}

.image-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}

.image-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}

.thumb {
  width: 96px;
  height: 96px;
  object-fit: cover;
  border-radius: 4px;
  border: 1px solid #e4e7ed;
}
</style>
