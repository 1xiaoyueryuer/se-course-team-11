<script setup lang="ts">
import { reactive, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import { ElMessage, type FormInstance, type FormRules } from "element-plus";

import { apiErrorMessage } from "@/api/client";
import { useAuthStore } from "@/stores/auth";
import { safeInternalPath } from "@/utils/navigation";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const formRef = ref<FormInstance>();
const submitting = ref(false);
const form = reactive({
  student_no: "",
  display_name: "",
  phone: "",
  password: "",
  confirm_password: "",
});

function validatePasswordStrength(
  _rule: unknown,
  value: string,
  callback: (error?: string | Error) => void,
): void {
  if (!/[A-Za-z]/.test(value) || !/\d/.test(value)) {
    callback(new Error("密码需同时包含字母和数字"));
    return;
  }
  callback();
}

function validateConfirmPassword(
  _rule: unknown,
  value: string,
  callback: (error?: string | Error) => void,
): void {
  if (value !== form.password) {
    callback(new Error("两次输入的密码不一致"));
    return;
  }
  callback();
}

const rules: FormRules = {
  student_no: [
    { required: true, message: "请输入学号", trigger: "blur" },
    {
      pattern: /^[A-Za-z0-9]{4,20}$/,
      message: "学号需为 4～20 位字母或数字",
      trigger: "blur",
    },
  ],
  display_name: [{ max: 50, message: "姓名不能超过 50 个字符", trigger: "blur" }],
  phone: [
    { required: true, message: "请输入手机号", trigger: "blur" },
    { pattern: /^1[3-9]\d{9}$/, message: "请输入正确的 11 位手机号", trigger: "blur" },
  ],
  password: [
    { required: true, message: "请输入密码", trigger: "blur" },
    { min: 8, max: 64, message: "密码需为 8～64 个字符", trigger: "blur" },
    { validator: validatePasswordStrength, trigger: "blur" },
  ],
  confirm_password: [
    { required: true, message: "请再次输入密码", trigger: "blur" },
    { validator: validateConfirmPassword, trigger: "blur" },
  ],
};

async function submit(): Promise<void> {
  if (!formRef.value) {
    return;
  }
  const valid = await formRef.value.validate().catch(() => false);
  if (!valid) {
    return;
  }
  submitting.value = true;
  try {
    await authStore.register({
      student_no: form.student_no.trim(),
      phone: form.phone.trim(),
      password: form.password,
      display_name: form.display_name.trim() || undefined,
    });
    ElMessage.success("注册成功，已自动登录");
    const redirect = safeInternalPath(route.query.redirect);
    await router.replace(redirect ?? { name: "student-tickets" });
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, "注册失败，请检查填写内容"));
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <div class="auth-page">
    <div class="auth-card auth-card-wide">
      <div class="auth-brand">
        <span class="brand-mark">答</span>
        <div>
          <div class="brand-title">校园事务咨询</div>
          <div class="brand-subtitle">学生提问 · 单位处理 · 进度可查</div>
        </div>
      </div>

      <h1 class="auth-heading">学生注册</h1>
      <p class="auth-hint">注册只需学号、手机号和密码；姓名可选填。</p>

      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-position="top"
        @submit.prevent="submit"
      >
        <el-form-item label="学号" prop="student_no">
          <el-input
            v-model="form.student_no"
            size="large"
            autocomplete="username"
            placeholder="4～20 位字母或数字"
          />
        </el-form-item>
        <el-form-item label="姓名（可选）" prop="display_name">
          <el-input
            v-model="form.display_name"
            size="large"
            maxlength="50"
            placeholder="单位回访时可称呼的姓名"
          />
        </el-form-item>
        <el-form-item label="手机号" prop="phone">
          <el-input
            v-model="form.phone"
            size="large"
            inputmode="numeric"
            maxlength="11"
            placeholder="11 位手机号"
          />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input
            v-model="form.password"
            size="large"
            type="password"
            show-password
            autocomplete="new-password"
            placeholder="8～64 位，需同时包含字母和数字"
          />
        </el-form-item>
        <el-form-item label="确认密码" prop="confirm_password">
          <el-input
            v-model="form.confirm_password"
            size="large"
            type="password"
            show-password
            autocomplete="new-password"
            placeholder="请再次输入密码"
          />
        </el-form-item>
        <el-button
          type="primary"
          size="large"
          native-type="submit"
          :loading="submitting"
          class="full-button"
        >
          注册并登录
        </el-button>
      </el-form>

      <p class="auth-footer">
        已有账号？
        <RouterLink :to="{ name: 'login' }">返回登录</RouterLink>
      </p>
    </div>
  </div>
</template>
