<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import {
  createTopic,
  createUnit,
  listTopics,
  listTopicUnits,
  listUnits,
  setTopicActive,
  setTopicUnit,
  setUnitActive,
  updateTopic,
  updateUnit,
} from '@/api/directory'
import type { Topic, TopicUnit, Unit } from '@/types/api'
import { promptReason, REASON_MIN_LENGTH, unitKindLabel } from '@/utils/prompt'

const tab = ref('units')
const units = ref<Unit[]>([])
const topics = ref<Topic[]>([])
const unitsTotal = ref(0)
const topicsTotal = ref(0)
const loading = ref(false)
const saving = ref(false)
const includeInactive = ref(true)

const unitQuery = reactive({ page: 1, page_size: 20, kind: '', q: '' })
const topicQuery = reactive({ page: 1, page_size: 20, q: '' })

const associations = ref<TopicUnit[]>([])
const associationsTotal = ref(0)
const associationLoading = ref(false)
const associationSaving = ref(false)
const topicOptions = ref<Topic[]>([])
const unitOptions = ref<Unit[]>([])
const associationQuery = reactive({
  page: 1,
  page_size: 20,
  topic_id: undefined as number | undefined,
  unit_id: undefined as number | undefined,
  include_inactive: false,
})

const associationForm = reactive({
  visible: false,
  topic_id: undefined as number | undefined,
  unit_id: undefined as number | undefined,
  is_active: true,
  reason: '',
})

const dialogTopicLinks = ref<TopicUnit[]>([])
const dialogLinksLoading = ref(false)
let dialogLinksRequest = 0

const dialogUnitOptions = computed(() =>
  unitOptions.value.map((unit) => {
    const link = dialogTopicLinks.value.find((item) => item.unit_id === unit.id)
    const base = `${unit.name}（${unitKindLabel(unit.kind)}）${unit.is_active ? '' : '（已停用）'}`
    if (link?.is_active) {
      return { id: unit.id, label: `${base}（已关联）`, disabled: true }
    }
    if (link) {
      return { id: unit.id, label: `${base}（已停用，保存将启用）`, disabled: false }
    }
    return { id: unit.id, label: base, disabled: false }
  }),
)

const associationDialogHint = computed(() => {
  if (!associationForm.topic_id) {
    return '请先选择主题，单位列表会自动排除已启用的关联。'
  }
  if (dialogLinksLoading.value) {
    return '正在加载该主题的已有关联…'
  }
  if (dialogTopicLinks.value.length === 0) {
    return '该主题暂无已有关联，可选择任意单位。'
  }
  return '已启用关联的单位已禁用；已停用的关联重新保存后会恢复启用。'
})

const unitForm = reactive({
  visible: false,
  mode: 'create' as 'create' | 'edit',
  id: 0,
  code: '',
  name: '',
  kind: 'department',
  description: '',
  sort_order: 0,
  row_version: 0,
  reason: '',
})

const topicForm = reactive({
  visible: false,
  mode: 'create' as 'create' | 'edit',
  id: 0,
  code: '',
  name: '',
  description: '',
  sort_order: 0,
  row_version: 0,
  reason: '',
})

async function loadUnits(): Promise<void> {
  loading.value = true
  try {
    const page = await listUnits({
      page: unitQuery.page,
      page_size: unitQuery.page_size,
      kind: unitQuery.kind || undefined,
      q: unitQuery.q || undefined,
      include_inactive: includeInactive.value,
    })
    units.value = page.items
    unitsTotal.value = page.total
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    loading.value = false
  }
}

async function loadTopics(): Promise<void> {
  loading.value = true
  try {
    const page = await listTopics({
      page: topicQuery.page,
      page_size: topicQuery.page_size,
      q: topicQuery.q || undefined,
      include_inactive: includeInactive.value,
    })
    topics.value = page.items
    topicsTotal.value = page.total
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    loading.value = false
  }
}

function openUnitCreate(): void {
  Object.assign(unitForm, {
    visible: true,
    mode: 'create',
    id: 0,
    code: '',
    name: '',
    kind: 'department',
    description: '',
    sort_order: 0,
    row_version: 0,
    reason: '',
  })
}

function openUnitEdit(unit: Unit): void {
  Object.assign(unitForm, {
    visible: true,
    mode: 'edit',
    id: unit.id,
    code: unit.code,
    name: unit.name,
    kind: unit.kind,
    description: unit.description ?? '',
    sort_order: unit.sort_order,
    row_version: unit.row_version,
    reason: '',
  })
}

async function submitUnit(): Promise<void> {
  saving.value = true
  try {
    if (unitForm.mode === 'create') {
      await createUnit({
        code: unitForm.code.trim(),
        name: unitForm.name.trim(),
        kind: unitForm.kind,
        description: unitForm.description.trim() || null,
        sort_order: unitForm.sort_order,
        reason: unitForm.reason.trim(),
      })
      ElMessage.success('单位已创建')
    } else {
      await updateUnit(unitForm.id, {
        name: unitForm.name.trim(),
        kind: unitForm.kind,
        description: unitForm.description.trim() || null,
        sort_order: unitForm.sort_order,
        expected_version: unitForm.row_version,
        reason: unitForm.reason.trim(),
      })
      ElMessage.success('单位已更新')
    }
    unitForm.visible = false
    await loadUnits()
  } catch (error) {
    const apiError = toApiError(error)
    ElMessage.error(errorText(error))
    if (apiError.status === 409 && apiError.fieldErrors.expected_version) {
      // 版本已过期：关闭旧表单并刷新列表，避免用户用旧数据反复覆盖。
      unitForm.visible = false
      await loadUnits()
    }
  } finally {
    saving.value = false
  }
}

async function toggleUnit(unit: Unit): Promise<void> {
  const active = !unit.is_active
  const reason = await promptReason(
    active ? '启用单位' : '停用单位',
    `将「${unit.name}」${active ? '启用' : '停用'}，请填写原因。`,
  )
  if (!reason) return
  try {
    await setUnitActive(unit.id, active, reason)
    ElMessage.success(active ? '单位已启用' : '单位已停用，学生端不再显示')
    await loadUnits()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  }
}

function openTopicCreate(): void {
  Object.assign(topicForm, {
    visible: true,
    mode: 'create',
    id: 0,
    code: '',
    name: '',
    description: '',
    sort_order: 0,
    row_version: 0,
    reason: '',
  })
}

function openTopicEdit(topic: Topic): void {
  Object.assign(topicForm, {
    visible: true,
    mode: 'edit',
    id: topic.id,
    code: topic.code,
    name: topic.name,
    description: topic.description ?? '',
    sort_order: topic.sort_order,
    row_version: topic.row_version,
    reason: '',
  })
}

async function submitTopic(): Promise<void> {
  saving.value = true
  try {
    if (topicForm.mode === 'create') {
      await createTopic({
        code: topicForm.code.trim(),
        name: topicForm.name.trim(),
        description: topicForm.description.trim() || null,
        sort_order: topicForm.sort_order,
        reason: topicForm.reason.trim(),
      })
      ElMessage.success('主题已创建')
    } else {
      await updateTopic(topicForm.id, {
        name: topicForm.name.trim(),
        description: topicForm.description.trim() || null,
        sort_order: topicForm.sort_order,
        expected_version: topicForm.row_version,
        reason: topicForm.reason.trim(),
      })
      ElMessage.success('主题已更新')
    }
    topicForm.visible = false
    await loadTopics()
  } catch (error) {
    const apiError = toApiError(error)
    ElMessage.error(errorText(error))
    if (apiError.status === 409 && apiError.fieldErrors.expected_version) {
      // 版本已过期：关闭旧表单并刷新列表，避免用户用旧数据反复覆盖。
      topicForm.visible = false
      await loadTopics()
    }
  } finally {
    saving.value = false
  }
}

async function toggleTopic(topic: Topic): Promise<void> {
  const active = !topic.is_active
  const reason = await promptReason(
    active ? '启用主题' : '停用主题',
    `将主题「${topic.name}」${active ? '启用' : '停用'}，请填写原因。`,
  )
  if (!reason) return
  try {
    await setTopicActive(topic.id, active, reason)
    ElMessage.success(active ? '主题已启用' : '主题已停用')
    await loadTopics()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  }
}

function errorText(error: unknown): string {
  const apiError = toApiError(error)
  const fields = Object.values(apiError.fieldErrors)
  return fields.length ? `${apiError.message}：${fields.join('；')}` : apiError.message
}

async function loadAssociations(): Promise<void> {
  associationLoading.value = true
  try {
    const page = await listTopicUnits({
      page: associationQuery.page,
      page_size: associationQuery.page_size,
      topic_id: associationQuery.topic_id || undefined,
      unit_id: associationQuery.unit_id || undefined,
      include_inactive: associationQuery.include_inactive,
    })
    associations.value = page.items
    associationsTotal.value = page.total
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    associationLoading.value = false
  }
}

async function loadAssociationOptions(): Promise<void> {
  try {
    const [allTopics, allUnits] = await Promise.all([
      (async () => {
        const all: Topic[] = []
        let page = 1
        while (true) {
          const result = await listTopics({ page, page_size: 100, include_inactive: true })
          all.push(...result.items)
          if (all.length >= result.total || result.items.length === 0) break
          page += 1
        }
        return all
      })(),
      (async () => {
        const all: Unit[] = []
        let page = 1
        while (true) {
          const result = await listUnits({ page, page_size: 100, include_inactive: true })
          all.push(...result.items)
          if (all.length >= result.total || result.items.length === 0) break
          page += 1
        }
        return all
      })(),
    ])
    topicOptions.value = allTopics
    unitOptions.value = allUnits
  } catch (error) {
    ElMessage.error(`关联选项加载失败：${errorText(error)}`)
  }
}

function searchAssociations(): void {
  associationQuery.page = 1
  void loadAssociations()
}

function openAssociationCreate(): void {
  dialogLinksRequest += 1
  dialogTopicLinks.value = []
  dialogLinksLoading.value = false
  Object.assign(associationForm, {
    visible: true,
    topic_id: undefined,
    unit_id: undefined,
    is_active: true,
    reason: '',
  })
}

async function loadDialogTopicLinks(topicId: number): Promise<void> {
  const requestId = ++dialogLinksRequest
  dialogLinksLoading.value = true
  dialogTopicLinks.value = []
  try {
    const all: TopicUnit[] = []
    let page = 1
    while (true) {
      const result = await listTopicUnits({
        topic_id: topicId,
        include_inactive: true,
        page,
        page_size: 100,
      })
      all.push(...result.items)
      if (all.length >= result.total || result.items.length === 0) break
      page += 1
    }
    if (requestId === dialogLinksRequest && associationForm.topic_id === topicId) {
      dialogTopicLinks.value = all
    }
  } catch (error) {
    if (requestId === dialogLinksRequest && associationForm.topic_id === topicId) {
      ElMessage.error(`已有关联加载失败：${errorText(error)}`)
    }
  } finally {
    if (requestId === dialogLinksRequest) {
      dialogLinksLoading.value = false
    }
  }
}

function handleAssociationTopicChange(topicId: number | undefined): void {
  associationForm.unit_id = undefined
  dialogTopicLinks.value = []
  if (!topicId) {
    dialogLinksRequest += 1
    dialogLinksLoading.value = false
    return
  }
  void loadDialogTopicLinks(topicId)
}

async function submitAssociation(): Promise<void> {
  if (!associationForm.topic_id || !associationForm.unit_id) {
    ElMessage.warning('请选择主题和单位')
    return
  }
  const selectedUnit = dialogUnitOptions.value.find(
    (option) => option.id === associationForm.unit_id,
  )
  if (selectedUnit?.disabled) {
    ElMessage.warning('该单位已与所选主题启用关联，请选择其他单位')
    return
  }
  if (associationForm.reason.trim().length < REASON_MIN_LENGTH) {
    ElMessage.warning(`原因至少 ${REASON_MIN_LENGTH} 个字`)
    return
  }
  const existingLink = dialogTopicLinks.value.find(
    (item) => item.unit_id === associationForm.unit_id,
  )
  associationSaving.value = true
  try {
    await setTopicUnit({
      topic_id: associationForm.topic_id,
      unit_id: associationForm.unit_id,
      is_active: associationForm.is_active,
      reason: associationForm.reason.trim(),
    })
    if (existingLink) {
      ElMessage.success(associationForm.is_active ? '关联已重新启用' : '关联已保存并停用')
    } else {
      ElMessage.success(associationForm.is_active ? '关联已创建并启用' : '关联已创建并停用')
    }
    associationForm.visible = false
    await loadAssociations()
  } catch (error) {
    const apiError = toApiError(error)
    ElMessage.error(errorText(error))
    if (apiError.status === 409) await loadAssociations()
  } finally {
    associationSaving.value = false
  }
}

async function toggleAssociation(row: TopicUnit): Promise<void> {
  const active = !row.is_active
  const reason = await promptReason(
    active ? '启用主题—单位关联' : '停用主题—单位关联',
    `将「${row.topic_name} → ${row.unit_name}」${active ? '启用' : '停用'}，请填写原因。`,
  )
  if (!reason) return
  try {
    await setTopicUnit({
      topic_id: row.topic_id,
      unit_id: row.unit_id,
      is_active: active,
      reason,
    })
    ElMessage.success(active ? '关联已启用' : '关联已停用')
    await loadAssociations()
  } catch (error) {
    const apiError = toApiError(error)
    ElMessage.error(errorText(error))
    if (apiError.status === 409) await loadAssociations()
  }
}

onMounted(async () => {
  await Promise.all([loadUnits(), loadTopics(), loadAssociations(), loadAssociationOptions()])
})
</script>

<template>
  <div class="page-card">
    <el-tabs v-model="tab">
      <el-tab-pane label="受理单位与学院" name="units">
        <div class="toolbar">
          <el-select v-model="unitQuery.kind" placeholder="全部类型" clearable style="width: 140px">
            <el-option label="部门" value="department" />
            <el-option label="学院" value="college" />
          </el-select>
          <el-input
            v-model="unitQuery.q"
            placeholder="名称或编码"
            clearable
            style="width: 200px"
            @keyup.enter="loadUnits"
          />
          <el-checkbox v-model="includeInactive" @change="loadUnits">包含已停用</el-checkbox>
          <el-button type="primary" @click="loadUnits">查询</el-button>
          <div class="spacer" />
          <el-button type="primary" @click="openUnitCreate">新增单位</el-button>
        </div>
        <el-table v-loading="loading" :data="units" border stripe>
          <el-table-column prop="code" label="编码" width="140" />
          <el-table-column prop="name" label="名称" min-width="180" />
          <el-table-column label="类型" width="90">
            <template #default="{ row }">{{ unitKindLabel(row.kind) }}</template>
          </el-table-column>
          <el-table-column prop="description" label="职责说明" min-width="240" show-overflow-tooltip />
          <el-table-column prop="sort_order" label="排序" width="80" />
          <el-table-column label="来源" width="120">
            <template #default="{ row }">
              <el-tag :type="row.source === 'admin' ? 'success' : 'warning'" size="small">
                {{ row.source === 'admin' ? '管理员录入' : '模拟快照' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.is_active ? 'success' : 'info'">
                {{ row.is_active ? '启用' : '停用' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="150" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openUnitEdit(row as Unit)">编辑</el-button>
              <el-button link type="primary" @click="toggleUnit(row as Unit)">
                {{ row.is_active ? '停用' : '启用' }}
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-pagination
          class="pager"
          layout="total, prev, pager, next"
          :total="unitsTotal"
          :current-page="unitQuery.page"
          :page-size="unitQuery.page_size"
          @current-change="
            (page: number) => {
              unitQuery.page = page
              void loadUnits()
            }
          "
        />
      </el-tab-pane>

      <el-tab-pane label="咨询主题" name="topics">
        <div class="toolbar">
          <el-input
            v-model="topicQuery.q"
            placeholder="名称或编码"
            clearable
            style="width: 200px"
            @keyup.enter="loadTopics"
          />
          <el-button type="primary" @click="loadTopics">查询</el-button>
          <div class="spacer" />
          <el-button type="primary" @click="openTopicCreate">新增主题</el-button>
        </div>
        <el-table v-loading="loading" :data="topics" border stripe>
          <el-table-column prop="code" label="编码" width="140" />
          <el-table-column prop="name" label="名称" min-width="180" />
          <el-table-column prop="description" label="说明" min-width="260" show-overflow-tooltip />
          <el-table-column prop="sort_order" label="排序" width="80" />
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.is_active ? 'success' : 'info'">
                {{ row.is_active ? '启用' : '停用' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="150" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openTopicEdit(row as Topic)">编辑</el-button>
              <el-button link type="primary" @click="toggleTopic(row as Topic)">
                {{ row.is_active ? '停用' : '启用' }}
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-pagination
          class="pager"
          layout="total, prev, pager, next"
          :total="topicsTotal"
          :current-page="topicQuery.page"
          :page-size="topicQuery.page_size"
          @current-change="
            (page: number) => {
              topicQuery.page = page
              void loadTopics()
            }
          "
        />
      </el-tab-pane>

      <el-tab-pane label="主题—单位关联" name="associations">
        <div class="toolbar">
          <el-select
            v-model="associationQuery.topic_id"
            placeholder="全部主题"
            clearable
            filterable
            style="width: 180px"
            @change="searchAssociations"
          >
            <el-option
              v-for="topic in topicOptions"
              :key="topic.id"
              :label="`${topic.name}${topic.is_active ? '' : '（已停用）'}`"
              :value="topic.id"
            />
          </el-select>
          <el-select
            v-model="associationQuery.unit_id"
            placeholder="全部单位"
            clearable
            filterable
            style="width: 220px"
            @change="searchAssociations"
          >
            <el-option
              v-for="unit in unitOptions"
              :key="unit.id"
              :label="`${unit.name}${unit.is_active ? '' : '（已停用）'}`"
              :value="unit.id"
            />
          </el-select>
          <el-checkbox v-model="associationQuery.include_inactive" @change="searchAssociations">
            包含停用关联
          </el-checkbox>
          <el-button type="primary" @click="searchAssociations">查询</el-button>
          <div class="spacer" />
          <el-button type="primary" @click="openAssociationCreate">新建关联</el-button>
        </div>

        <el-table
          v-loading="associationLoading"
          :data="associations"
          border
          stripe
          empty-text="暂无主题—单位关联"
        >
          <el-table-column prop="topic_name" label="主题名称" min-width="180" />
          <el-table-column prop="unit_name" label="单位名称" min-width="240" />
          <el-table-column label="启用状态" width="100">
            <template #default="{ row }: { row: TopicUnit }">
              <el-tag :type="row.is_active ? 'success' : 'info'">
                {{ row.is_active ? '启用' : '停用' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="120" fixed="right">
            <template #default="{ row }: { row: TopicUnit }">
              <el-button link type="primary" @click="toggleAssociation(row)">
                {{ row.is_active ? '停用' : '启用' }}
              </el-button>
            </template>
          </el-table-column>
        </el-table>

        <el-pagination
          class="pager"
          layout="total, prev, pager, next"
          :total="associationsTotal"
          :current-page="associationQuery.page"
          :page-size="associationQuery.page_size"
          @current-change="
            (page: number) => {
              associationQuery.page = page
              void loadAssociations()
            }
          "
        />
      </el-tab-pane>
    </el-tabs>

    <el-dialog
      v-model="unitForm.visible"
      :title="unitForm.mode === 'create' ? '新增单位' : '编辑单位'"
      width="560px"
    >
      <el-form label-width="100px">
        <el-form-item label="编码" required>
          <el-input v-model="unitForm.code" :disabled="unitForm.mode === 'edit'" placeholder="小写字母数字，建立后不可改" />
        </el-form-item>
        <el-form-item label="名称" required>
          <el-input v-model="unitForm.name" />
        </el-form-item>
        <el-form-item label="类型" required>
          <el-select v-model="unitForm.kind" style="width: 100%">
            <el-option label="部门" value="department" />
            <el-option label="学院" value="college" />
          </el-select>
        </el-form-item>
        <el-form-item label="职责说明">
          <el-input v-model="unitForm.description" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="unitForm.sort_order" :min="0" :max="9999" />
        </el-form-item>
        <el-form-item label="原因" required>
          <el-input v-model="unitForm.reason" placeholder="至少 4 个字，会记入审计" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="unitForm.visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitUnit">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="topicForm.visible"
      :title="topicForm.mode === 'create' ? '新增主题' : '编辑主题'"
      width="520px"
    >
      <el-form label-width="90px">
        <el-form-item label="编码" required>
          <el-input v-model="topicForm.code" :disabled="topicForm.mode === 'edit'" placeholder="小写字母数字，建立后不可改" />
        </el-form-item>
        <el-form-item label="名称" required>
          <el-input v-model="topicForm.name" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="topicForm.description" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="topicForm.sort_order" :min="0" :max="9999" />
        </el-form-item>
        <el-form-item label="原因" required>
          <el-input v-model="topicForm.reason" placeholder="至少 4 个字，会记入审计" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="topicForm.visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitTopic">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="associationForm.visible" title="新建主题—单位关联" width="540px">
      <el-form label-width="100px">
        <el-form-item label="主题" required>
          <el-select
            v-model="associationForm.topic_id"
            filterable
            placeholder="请选择主题"
            style="width: 100%"
            @change="handleAssociationTopicChange"
          >
            <el-option
              v-for="topic in topicOptions"
              :key="topic.id"
              :label="`${topic.name}${topic.is_active ? '' : '（已停用）'}`"
              :value="topic.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="单位" required>
          <el-select
            v-model="associationForm.unit_id"
            filterable
            :disabled="!associationForm.topic_id || dialogLinksLoading"
            :placeholder="
              !associationForm.topic_id
                ? '请先选择主题'
                : dialogLinksLoading
                  ? '正在加载已有关联…'
                  : '请选择单位'
            "
            style="width: 100%"
          >
            <el-option
              v-for="option in dialogUnitOptions"
              :key="option.id"
              :label="option.label"
              :value="option.id"
              :disabled="option.disabled"
            />
          </el-select>
          <div class="association-hint">{{ associationDialogHint }}</div>
        </el-form-item>
        <el-form-item label="关联状态" required>
          <el-radio-group v-model="associationForm.is_active">
            <el-radio :value="true">启用</el-radio>
            <el-radio :value="false">停用</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="原因" required>
          <el-input
            v-model="associationForm.reason"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="至少 4 个字，会记入目录审计"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="associationForm.visible = false">取消</el-button>
        <el-button type="primary" :loading="associationSaving" @click="submitAssociation">
          保存
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}

.association-hint {
  margin-top: 6px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
}
</style>
