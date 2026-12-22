<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import {
  ElMessage,
  type FormInstance,
  type FormRules,
  type UploadFile,
  type UploadFiles,
  type UploadUserFile,
} from "element-plus";

import { apiErrorMessage } from "@/api/client";
import { createTicket } from "@/api/tickets";
import { fetchUnits } from "@/api/units";
import UnitSelect from "@/components/UnitSelect.vue";
import { useAuthStore } from "@/stores/auth";
import type { Unit } from "@/types/api";

const MAX_IMAGES = 3;
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const ALLOWED_IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp", "image/gif"];

const router = useRouter();
const authStore = useAuthStore();

const formRef = ref<FormInstance>();
const units = ref<Unit[]>([]);
const unitsLoading = ref(false);
const unitsError = ref("");
const fileList = ref<UploadUserFile[]>([]);
const submitting = ref(false);
const form = reactive({
  unit_id: null as number | null,
  content: "",
  contact_phone: authStore.user?.phone ?? "",
});

const rules: FormRules = {
  unit_id: [{ required: true, message: "请选择受理单位", trigger: "change" }],
  content: [
    { required: true, message: "请输入问题正文", trigger: "blur" },
    { min: 10, max: 2000, message: "问题正文需为 10～2000 个字符", trigger: "blur" },
  ],
  contact_phone: [{ max: 20, message: "预留电话不能超过 20 个字符", trigger: "blur" }],
};

async function loadUnits(): Promise<void> {
  unitsLoading.value = true;
  unitsError.value = "";
  try {
    units.value = await fetchUnits();
  } catch (error) {
    unitsError.value = apiErrorMessage(error, "单位列表加载失败");
  } finally {
    unitsLoading.value = false;
  }
}

function removeFile(uid: number): void {
  fileList.value = fileList.value.filter((file) => file.uid !== uid);
}

function handleFileChange(file: UploadFile, files: UploadFiles): void {
  if (!file.raw) {
    return;
  }
  if (!ALLOWED_IMAGE_TYPES.includes(file.raw.type)) {
    removeFile(file.uid);
    ElMessage.error("只支持 jpg、png、webp、gif 格式的图片");
    return;
  }
  if (file.raw.size > MAX_IMAGE_BYTES) {
    removeFile(file.uid);
    ElMessage.error("单张图片不能超过 5MB");
    return;
  }
  if (files.length > MAX_IMAGES) {
    removeFile(file.uid);
    ElMessage.warning(`最多上传 ${MAX_IMAGES} 张图片`);
  }
}

function handleExceed(): void {
  ElMessage.warning(`最多上传 ${MAX_IMAGES} 张图片`);
}

async function submit(): Promise<void> {
  if (!formRef.value) {
    return;
  }
  const valid = await formRef.value.validate().catch(() => false);
  if (!valid) {
    return;
  }
  const content = form.content.trim();
  if (content.length < 10 || content.length > 2000) {
    ElMessage.error("问题正文需为 10～2000 个字符");
    return;
  }
  if (form.unit_id === null) {
    return;
  }
  if (fileList.value.length > MAX_IMAGES) {
    ElMessage.warning(`最多上传 ${MAX_IMAGES} 张图片`);
    return;
  }

  submitting.value = true;
  try {
    const images = fileList.value
      .map((file) => file.raw)
      .filter((file): file is NonNullable<typeof file> => Boolean(file));
    const created = await createTicket({
      unit_id: form.unit_id,
      content,
      contact_phone: form.contact_phone.trim() || undefined,
      images,
    });
    ElMessage.success(`提交成功，单号 ${created.ticket.public_no}`);
    await router.push({ name: "student-ticket-detail", params: { id: created.ticket.id } });
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, "提交失败，请检查填写内容和图片后重试"));
  } finally {
    submitting.value = false;
  }
}

function goBack(): void {
  void router.push({ name: "student-tickets" });
}

onMounted(() => {
  void loadUnits();
});
</script>

<template>
  <section class="page-section">
    <header class="page-header">
      <div>
        <h1 class="page-title">我要提问</h1>
        <p class="page-subtitle">请选择受理单位并尽量写清时间、地点和具体诉求。</p>
      </div>
      <div class="page-actions">
        <el-button @click="goBack">返回问题广场</el-button>
      </div>
    </header>

    <el-alert
      v-if="unitsError"
      :title="unitsError"
      type="error"
      :closable="false"
      show-icon
      class="inline-alert"
    >
      <el-button size="small" text type="primary" @click="loadUnits">重新加载单位</el-button>
    </el-alert>

    <div class="content-card form-card">
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-position="top"
        @submit.prevent="submit"
      >
        <el-form-item label="受理单位" prop="unit_id">
          <UnitSelect
            v-model="form.unit_id"
            :units="units"
            :loading="unitsLoading"
            placeholder="请选择部门或学院"
          />
        </el-form-item>

        <el-form-item label="问题正文" prop="content">
          <el-input
            v-model="form.content"
            type="textarea"
            :rows="7"
            maxlength="2000"
            show-word-limit
            placeholder="请描述你遇到的问题（10～2000 个字符）"
          />
        </el-form-item>

        <el-form-item label="图片（可选）">
          <div class="upload-wrapper">
            <el-upload
              v-model:file-list="fileList"
              list-type="picture-card"
              :auto-upload="false"
              :limit="MAX_IMAGES"
              accept="image/jpeg,image/png,image/webp,image/gif"
              :on-change="handleFileChange"
              :on-exceed="handleExceed"
            >
              <div class="upload-trigger">
                <span class="upload-plus">+</span>
                <span>添加图片</span>
              </div>
            </el-upload>
            <p class="field-hint">最多 {{ MAX_IMAGES }} 张，单张不超过 5MB，支持 jpg、png、webp、gif。</p>
          </div>
        </el-form-item>

        <el-form-item label="预留电话" prop="contact_phone">
          <el-input
            v-model="form.contact_phone"
            maxlength="20"
            placeholder="默认使用本人手机号"
          />
          <p class="field-hint">默认使用当前账号手机号，可填写其他联系电话供单位回访。</p>
        </el-form-item>

        <el-form-item>
          <el-button
            type="primary"
            size="large"
            native-type="submit"
            :loading="submitting"
          >
            提交问题
          </el-button>
          <el-button size="large" :disabled="submitting" @click="goBack">取消</el-button>
        </el-form-item>
      </el-form>
    </div>
  </section>
</template>

<style scoped>
.form-card {
  max-width: 900px;
}

.upload-wrapper {
  width: 100%;
}

.upload-trigger {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  color: #909399;
  font-size: 13px;
}

.upload-plus {
  color: #409eff;
  font-size: 28px;
  line-height: 1;
}

.field-hint {
  width: 100%;
  margin: 8px 0 0;
  color: #909399;
  font-size: 12px;
  line-height: 1.6;
}
</style>
