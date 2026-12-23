<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import {
  createTopic,
  createUnit,
  listTopics,
  listUnits,
  setTopicActive,
  setUnitActive,
  updateTopic,
  updateUnit,
} from '@/api/directory'
import type { Topic, Unit } from '@/types/api'
import { promptReason, unitKindLabel } from '@/utils/prompt'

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

const unitForm = reactive({
  visible: false,
  mode: 'create' as 'create' | 'edit',
  id: 0,
  code: '',
  name: '',
  kind: 'department',
  description: '',
  sort_order: 0,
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
        reason: unitForm.reason.trim(),
      })
      ElMessage.success('单位已更新')
    }
    unitForm.visible = false
    await loadUnits()
  } catch (error) {
    const apiError = toApiError(error)
    ElMessage.error(
      Object.values(apiError.fieldErrors).length
        ? `${apiError.message}：${Object.values(apiError.fieldErrors).join('；')}`
        : apiError.message,
    )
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
        reason: topicForm.reason.trim(),
      })
      ElMessage.success('主题已更新')
    }
    topicForm.visible = false
    await loadTopics()
  } catch (error) {
    const apiError = toApiError(error)
    ElMessage.error(
      Object.values(apiError.fieldErrors).length
        ? `${apiError.message}：${Object.values(apiError.fieldErrors).join('；')}`
        : apiError.message,
    )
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

onMounted(async () => {
  await Promise.all([loadUnits(), loadTopics()])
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
  </div>
</template>

<style scoped>
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
