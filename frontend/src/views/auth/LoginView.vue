<script setup lang="ts">
import { reactive, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import { ElMessage, type FormInstance, type FormRules } from "element-plus";

import { apiErrorMessage } from "@/api/client";
import { useAuthStore } from "@/stores/auth";
import { homeRouteName, safeInternalPath } from "@/utils/navigation";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const formRef = ref<FormInstance>();
const submitting = ref(false);
const form = reactive({
  username: "",
  password: "",
});

const rules: FormRules = {
  username: [{ required: true, message: "请输入账号", trigger: "blur" }],
  password: [{ required: true, message: "请输入密码", trigger: "blur" }],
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
    const user = await authStore.login({
      username: form.username.trim(),
      password: form.password,
    });
    ElMessage.success("登录成功");
    const redirect = safeInternalPath(route.query.redirect);
    await router.replace(redirect ?? { name: homeRouteName(user.role) });
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, "登录失败，请检查账号和密码"));
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <div class="auth-page">
    <div class="auth-card">
      <div class="auth-brand">
        <span class="brand-mark">答</span>
        <div>
          <div class="brand-title">校园事务咨询</div>
          <div class="brand-subtitle">学生提问 · 单位处理 · 进度可查</div>
        </div>
      </div>

      <h1 class="auth-heading">登录</h1>
      <p class="auth-hint">学生使用学号登录，单位负责人使用单位编码登录。</p>

      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-position="top"
        @submit.prevent="submit"
      >
        <el-form-item label="账号" prop="username">
          <el-input
            v-model="form.username"
            size="large"
            autocomplete="username"
            placeholder="学号或单位编码"
          />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input
            v-model="form.password"
            size="large"
            type="password"
            show-password
            autocomplete="current-password"
            placeholder="请输入密码"
          />
        </el-form-item>
        <el-button
          type="primary"
          size="large"
          native-type="submit"
          :loading="submitting"
          class="full-button"
        >
          登录
        </el-button>
      </el-form>

      <p class="auth-footer">
        还没有学生账号？
        <RouterLink :to="{ name: 'register' }">去注册</RouterLink>
      </p>
    </div>
  </div>
</template>
