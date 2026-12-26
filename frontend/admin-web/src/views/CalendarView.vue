<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import {
  getCalendar,
  getDeadlineSettings,
  resetCalendarDay,
  setCalendarDay,
  updateDeadlineSettings,
} from '@/api/directory'
import type { CalendarDay, DeadlineSettings } from '@/types/api'
import { formatDateTime, promptReason } from '@/utils/prompt'

const tab = ref('calendar')
const loading = ref(false)
const saving = ref(false)

const range = ref<[string, string] | null>(null)
const days = ref<CalendarDay[]>([])
const workdayCount = ref(0)

const settings = ref<DeadlineSettings | null>(null)
const deadlineForm = reactive({ workdays: 3, note: '', reason: '' })

const dayForm = reactive({
  visible: false,
  date: '',
  is_workday: true,
  note: '',
  reason: '',
})

function defaultRange(): [string, string] {
  const today = new Date()
  const start = new Date(today.getFullYear(), today.getMonth(), 1)
  const end = new Date(today.getFullYear(), today.getMonth() + 1, 0)
  const iso = (value: Date): string =>
    `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(
      value.getDate(),
    ).padStart(2, '0')}`
  return [iso(start), iso(end)]
}

async function loadCalendar(): Promise<void> {
  const [start, end] = range.value ?? defaultRange()
  range.value = [start, end]
  loading.value = true
  try {
    const window = await getCalendar(start, end)
    days.value = window.days
    workdayCount.value = window.workday_count
  } catch (error) {
    const apiError = toApiError(error)
    ElMessage.error(
      Object.values(apiError.fieldErrors).length
        ? `${apiError.message}：${Object.values(apiError.fieldErrors).join('；')}`
        : apiError.message,
    )
  } finally {
    loading.value = false
  }
}

async function loadDeadline(): Promise<void> {
  loading.value = true
  try {
    settings.value = await getDeadlineSettings()
    deadlineForm.workdays = settings.value.current.workdays
    deadlineForm.note = settings.value.current.note ?? ''
    deadlineForm.reason = ''
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    loading.value = false
  }
}

function openDay(day: CalendarDay): void {
  Object.assign(dayForm, {
    visible: true,
    date: day.date,
    is_workday: day.is_workday,
    note: day.note ?? '',
    reason: '',
  })
}

async function submitDay(): Promise<void> {
  saving.value = true
  try {
    await setCalendarDay(dayForm.date, {
      is_workday: dayForm.is_workday,
      note: dayForm.note.trim() || null,
      reason: dayForm.reason.trim(),
    })
    dayForm.visible = false
    ElMessage.success('已更新该日期的工作日设置')
    await loadCalendar()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    saving.value = false
  }
}

async function resetDay(day: CalendarDay): Promise<void> {
  const reason = await promptReason('恢复默认规则', `将 ${day.date} 恢复为默认工作日规则，请填写原因。`)
  if (!reason) return
  try {
    await resetCalendarDay(day.date, reason)
    ElMessage.success('已恢复默认规则')
    await loadCalendar()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  }
}

async function submitDeadline(): Promise<void> {
  saving.value = true
  try {
    await updateDeadlineSettings({
      workdays: deadlineForm.workdays,
      note: deadlineForm.note.trim() || null,
      reason: deadlineForm.reason.trim(),
    })
    ElMessage.success('已生成新的时限版本，历史版本保留')
    await loadDeadline()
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

onMounted(async () => {
  await Promise.all([loadCalendar(), loadDeadline()])
})
</script>

<template>
  <div class="page-card">
    <el-tabs v-model="tab">
      <el-tab-pane label="工作日历" name="calendar">
        <div class="toolbar">
          <el-date-picker
            v-model="range"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
          />
          <el-button type="primary" @click="loadCalendar">查询</el-button>
          <span class="muted">区间内工作日 {{ workdayCount }} 天；默认周一至周五为工作日，已预置 2026—2027 年国家法定节假日及调休安排，管理员设置优先。</span>
        </div>
        <el-table v-loading="loading" :data="days" border stripe height="460">
          <el-table-column prop="date" label="日期" width="140" />
          <el-table-column label="工作日" width="110">
            <template #default="{ row }">
              <el-tag :type="row.is_workday ? 'success' : 'info'">
                {{ row.is_workday ? '工作日' : '休息' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="note" label="说明" min-width="200" />
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openDay(row as CalendarDay)">设置</el-button>
              <el-button link type="primary" @click="resetDay(row as CalendarDay)">恢复默认</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="答复时限" name="deadline">
        <el-alert
          type="info"
          :closable="false"
          title="默认 3 个工作日；调整会生成新版本，历史版本保留用于追溯，只影响之后新产生的期限。"
        />
        <el-form class="form" label-width="130px">
          <el-form-item label="工作日数" required>
            <el-input-number v-model="deadlineForm.workdays" :min="1" :max="30" />
          </el-form-item>
          <el-form-item label="说明">
            <el-input v-model="deadlineForm.note" placeholder="如：2026 春季学期起调整为 5 个工作日" />
          </el-form-item>
          <el-form-item label="原因" required>
            <el-input v-model="deadlineForm.reason" placeholder="至少 4 个字，会记入审计" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="saving" @click="submitDeadline">生成新版本</el-button>
          </el-form-item>
        </el-form>

        <h4>当前设置</h4>
        <el-descriptions v-if="settings" :column="3" border>
          <el-descriptions-item label="版本">{{ settings.current.version }}</el-descriptions-item>
          <el-descriptions-item label="工作日数">{{ settings.current.workdays }}</el-descriptions-item>
          <el-descriptions-item label="更新时间">
            {{ formatDateTime(settings.current.updated_at) }}
          </el-descriptions-item>
          <el-descriptions-item label="说明" :span="3">
            {{ settings.current.note ?? '—' }}
          </el-descriptions-item>
        </el-descriptions>

        <h4>历史版本</h4>
        <el-table :data="settings?.history ?? []" border size="small">
          <el-table-column prop="version" label="版本" width="90" />
          <el-table-column prop="workdays" label="工作日数" width="110" />
          <el-table-column prop="effective_from" label="生效日期" width="130" />
          <el-table-column prop="note" label="说明" min-width="220" />
          <el-table-column label="更新时间" width="150">
            <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="dayForm.visible" :title="`设置 ${dayForm.date}`" width="460px">
      <el-form label-width="90px">
        <el-form-item label="是否工作日">
          <el-switch v-model="dayForm.is_workday" active-text="工作日" inactive-text="休息" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="dayForm.note" placeholder="如：法定节假日、调休上班" />
        </el-form-item>
        <el-form-item label="原因" required>
          <el-input v-model="dayForm.reason" placeholder="至少 4 个字，会记入审计" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dayForm.visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitDay">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.form {
  max-width: 520px;
  margin-top: 16px;
}

h4 {
  margin: 20px 0 8px;
}
</style>
