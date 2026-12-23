<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { listUnits } from '@/api/directory'
import {
  createUser,
  getUser,
  listUserAudits,
  listUsers,
  resetUserPassword,
  setUserActive,
  updateUser,
} from '@/api/users'
import type { AdminUser, Unit, UserAudit } from '@/types/api'
import { formatDateTime, promptReason, roleLabel } from '@/utils/prompt'

const users = ref<AdminUser[]>([])
const units = ref<Unit[]>([])
const audits = ref<UserAudit[]>([])
const total = ref(0)
const loading = ref(false)
const saving = ref(false)
const errorMessage = ref('')

const query = reactive({
  page: 1,
  page_size: 20,
  role: '',
  activeState: '',
  q: '',
})

const createForm = reactive({
  visible: false,
  username: '',
  password: '',
  display_name: '',
  role: 'student',
  student_no: '',
  identity_category: '',
  unit_id: null as number | null,
  phone: '',
  reason: '',
})

const editForm = reactive({
  visible: false,
  user_id: 0,
  display_name: '',
  student_no: '',
  identity_category: '',
  unit_id: null as number | null,
  phone: '',
  reason: '',
})

const resetForm = reactive({ visible: false, user_id: 0, username: '', password: '', reason: '' })
const auditDrawer = reactive({ visible: false, user_id: 0, username: '' })

function isActiveFilter(): boolean | undefined {
  if (query.activeState === 'active') return true
  if (query.activeState === 'inactive') return false
  return undefined
}

async function load(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    const page = await listUsers({
      page: query.page,
      page_size: query.page_size,
      role: query.role || undefined,
      is_active: isActiveFilter(),
      q: query.q || undefined,
    })
    users.value = page.items
    total.value = page.total
  } catch (error) {
    errorMessage.value = toApiError(error).message
  } finally {
    loading.value = false
  }
}

async function loadUnits(): Promise<void> {
  try {
    const page = await listUnits({ page_size: 100 })
    units.value = page.items
  } catch {
    units.value = []
  }
}

function search(): void {
  query.page = 1
  void load()
}

function unitLabel(unitId: number | null): string {
  if (unitId === null) return '—'
  const unit = units.value.find((item) => item.id === unitId)
  return unit ? unit.name : `#${unitId}`
}

function openCreate(): void {
  Object.assign(createForm, {
    visible: true,
    username: '',
    password: '',
    display_name: '',
    role: 'student',
    student_no: '',
    identity_category: '',
    unit_id: null,
    phone: '',
    reason: '',
  })
}

async function submitCreate(): Promise<void> {
  saving.value = true
  try {
    await createUser({
      username: createForm.username.trim(),
      password: createForm.password,
      display_name: createForm.display_name.trim(),
      role: createForm.role,
      student_no: createForm.student_no.trim() || null,
      identity_category: createForm.identity_category.trim() || null,
      unit_id: createForm.unit_id,
      unit_code: null,
      unit_name: createForm.unit_id
        ? (units.value.find((item) => item.id === createForm.unit_id)?.name ?? null)
        : null,
      phone: createForm.phone.trim() || null,
      reason: createForm.reason.trim(),
    })
    createForm.visible = false
    ElMessage.success('账号已创建')
    await load()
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

async function openEdit(user: AdminUser): Promise<void> {
  try {
    const detail = await getUser(user.user_id)
    Object.assign(editForm, {
      visible: true,
      user_id: detail.user_id,
      display_name: detail.display_name,
      student_no: detail.student_no ?? '',
      identity_category: detail.identity_category ?? '',
      unit_id: detail.unit_id,
      phone: detail.phone ?? '',
      reason: '',
    })
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  }
}

async function submitEdit(): Promise<void> {
  saving.value = true
  try {
    await updateUser(editForm.user_id, {
      display_name: editForm.display_name.trim(),
      student_no: editForm.student_no.trim() || null,
      identity_category: editForm.identity_category.trim() || null,
      unit_id: editForm.unit_id,
      unit_code: editForm.unit_id
        ? (units.value.find((item) => item.id === editForm.unit_id)?.code ?? null)
        : null,
      unit_name: editForm.unit_id
        ? (units.value.find((item) => item.id === editForm.unit_id)?.name ?? null)
        : null,
      phone: editForm.phone.trim() || null,
      reason: editForm.reason.trim(),
    })
    editForm.visible = false
    ElMessage.success('账号资料已更新')
    await load()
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

async function toggleActive(user: AdminUser): Promise<void> {
  const active = !user.is_active
  const reason = await promptReason(
    active ? '启用账号' : '停用账号',
    `将账号 ${user.username} ${active ? '启用' : '停用'}，请填写原因（会记入审计）。`,
  )
  if (!reason) return
  try {
    await setUserActive(user.user_id, active, reason)
    ElMessage.success(active ? '账号已启用' : '账号已停用，该账号的登录态立即失效')
    await load()
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  }
}

function openReset(user: AdminUser): void {
  Object.assign(resetForm, {
    visible: true,
    user_id: user.user_id,
    username: user.username,
    password: '',
    reason: '',
  })
}

async function submitReset(): Promise<void> {
  saving.value = true
  try {
    await resetUserPassword(resetForm.user_id, resetForm.password, resetForm.reason.trim())
    resetForm.visible = false
    ElMessage.success('口令已重置，该账号原有登录态已失效')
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

async function openAudits(user: AdminUser): Promise<void> {
  auditDrawer.visible = true
  auditDrawer.user_id = user.user_id
  auditDrawer.username = user.username
  audits.value = []
  try {
    const page = await listUserAudits(user.user_id, 1, 20)
    audits.value = page.items
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  }
}

onMounted(async () => {
  await Promise.all([load(), loadUnits()])
})
</script>

<template>
  <div class="page-card">
    <div class="toolbar">
      <el-select v-model="query.role" placeholder="全部角色" clearable style="width: 150px">
        <el-option label="学生" value="student" />
        <el-option label="经办人员" value="staff" />
        <el-option label="学校管理员" value="admin" />
      </el-select>
      <el-select v-model="query.activeState" placeholder="全部状态" clearable style="width: 130px">
        <el-option label="启用" value="active" />
        <el-option label="停用" value="inactive" />
      </el-select>
      <el-input
        v-model="query.q"
        placeholder="用户名／显示名／学号工号"
        style="width: 220px"
        clearable
        @keyup.enter="search"
      />
      <el-button type="primary" @click="search">查询</el-button>
      <div class="spacer" />
      <el-button type="primary" @click="openCreate">预置账号</el-button>
    </div>

    <el-alert v-if="errorMessage" :title="errorMessage" type="error" :closable="false" />

    <el-table v-loading="loading" :data="users" border stripe>
      <el-table-column prop="username" label="用户名" width="150" />
      <el-table-column prop="display_name" label="显示名" width="130" />
      <el-table-column label="角色" width="110">
        <template #default="{ row }">{{ roleLabel(row.role) }}</template>
      </el-table-column>
      <el-table-column prop="student_no" label="学号／工号" width="130" />
      <el-table-column label="学院／单位" min-width="160">
        <template #default="{ row }">{{ row.unit_name ?? unitLabel(row.unit_id) }}</template>
      </el-table-column>
      <el-table-column label="电话" width="130">
        <template #default="{ row }">{{ row.phone_masked ?? '未绑定' }}</template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag :type="row.is_active ? 'success' : 'info'">
            {{ row.is_active ? '启用' : '停用' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="260" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row as AdminUser)">编辑</el-button>
          <el-button link type="primary" @click="toggleActive(row as AdminUser)">
            {{ row.is_active ? '停用' : '启用' }}
          </el-button>
          <el-button link type="primary" @click="openReset(row as AdminUser)">重置口令</el-button>
          <el-button link type="primary" @click="openAudits(row as AdminUser)">审计</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      class="pager"
      layout="total, prev, pager, next, sizes"
      :total="total"
      :current-page="query.page"
      :page-size="query.page_size"
      :page-sizes="[10, 20, 50]"
      @current-change="
        (page: number) => {
          query.page = page
          void load()
        }
      "
      @size-change="
        (size: number) => {
          query.page_size = size
          query.page = 1
          void load()
        }
      "
    />

    <el-dialog v-model="createForm.visible" title="预置账号" width="520px">
      <el-form label-width="110px">
        <el-form-item label="用户名" required>
          <el-input v-model="createForm.username" placeholder="字母开头，4—64 位" />
        </el-form-item>
        <el-form-item label="初始口令" required>
          <el-input v-model="createForm.password" type="password" show-password placeholder="至少 8 位" />
        </el-form-item>
        <el-form-item label="显示名" required>
          <el-input v-model="createForm.display_name" />
        </el-form-item>
        <el-form-item label="角色" required>
          <el-select v-model="createForm.role" style="width: 100%">
            <el-option label="学生" value="student" />
            <el-option label="经办人员" value="staff" />
            <el-option label="学校管理员" value="admin" />
          </el-select>
        </el-form-item>
        <el-form-item label="学号／工号">
          <el-input v-model="createForm.student_no" placeholder="模拟学号或工号" />
        </el-form-item>
        <el-form-item label="身份类别">
          <el-input v-model="createForm.identity_category" placeholder="如：本科生、工作人员" />
        </el-form-item>
        <el-form-item label="学院／单位">
          <el-select v-model="createForm.unit_id" clearable filterable style="width: 100%">
            <el-option v-for="unit in units" :key="unit.id" :label="unit.name" :value="unit.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="电话">
          <el-input v-model="createForm.phone" placeholder="受限字段，仅管理员详情可见完整值" />
        </el-form-item>
        <el-form-item label="原因" required>
          <el-input v-model="createForm.reason" placeholder="至少 4 个字，会记入审计" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createForm.visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="editForm.visible" title="编辑账号资料" width="520px">
      <el-form label-width="110px">
        <el-form-item label="显示名">
          <el-input v-model="editForm.display_name" />
        </el-form-item>
        <el-form-item label="学号／工号">
          <el-input v-model="editForm.student_no" />
        </el-form-item>
        <el-form-item label="身份类别">
          <el-input v-model="editForm.identity_category" />
        </el-form-item>
        <el-form-item label="学院／单位">
          <el-select v-model="editForm.unit_id" clearable filterable style="width: 100%">
            <el-option v-for="unit in units" :key="unit.id" :label="unit.name" :value="unit.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="电话">
          <el-input v-model="editForm.phone" />
        </el-form-item>
        <el-form-item label="原因" required>
          <el-input v-model="editForm.reason" placeholder="至少 4 个字，会记入审计" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editForm.visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitEdit">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="resetForm.visible" :title="`重置口令：${resetForm.username}`" width="460px">
      <el-form label-width="90px">
        <el-form-item label="新口令" required>
          <el-input v-model="resetForm.password" type="password" show-password placeholder="至少 8 位" />
        </el-form-item>
        <el-form-item label="原因" required>
          <el-input v-model="resetForm.reason" placeholder="至少 4 个字，会记入审计" />
        </el-form-item>
      </el-form>
      <p class="muted">重置后该账号已有登录态立即失效，需要重新登录。</p>
      <template #footer>
        <el-button @click="resetForm.visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitReset">确认重置</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="auditDrawer.visible" :title="`账号审计：${auditDrawer.username}`" size="46%">
      <el-table :data="audits" border size="small">
        <el-table-column label="时间" width="140">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="action" label="动作" width="120" />
        <el-table-column prop="reason" label="原因" min-width="140" />
        <el-table-column prop="request_id" label="request_id" min-width="180" />
      </el-table>
    </el-drawer>
  </div>
</template>

<style scoped>
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
