<script setup lang="ts">
import { reactive, ref } from "vue";
import { ElMessage, type FormInstance, type FormRules } from "element-plus";

import { apiErrorMessage } from "@/api/client";
import { useAuthStore } from "@/stores/auth";

const authStore = useAuthStore();
const formRef = ref<FormInstance>();
const submitting = ref(false);
const form = reactive({
  current_password: "",
  new_password: "",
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
  if (value !== form.new_password) {
    callback(new Error("两次输入的密码不一致"));
    return;
  }
  callback();
}

const rules: FormRules = {
  current_password: [{ required: true, message: "请输入当前密码", trigger: "blur" }],
  new_password: [
    { required: true, message: "请输入新密码", trigger: "blur" },
    { min: 8, max: 64, message: "新密码需为 8～64 个字符", trigger: "blur" },
    { validator: validatePasswordStrength, trigger: "blur" },
  ],
  confirm_password: [
    { required: true, message: "请再次输入新密码", trigger: "blur" },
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
    const message = await authStore.changePassword({
      current_password: form.current_password,
      new_password: form.new_password,
    });
    ElMessage.success(message || "密码已修改");
    formRef.value.resetFields();
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, "修改密码失败"));
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <el-form
    ref="formRef"
    :model="form"
    :rules="rules"
    label-width="96px"
    status-icon
    class="password-form"
  >
    <el-form-item label="当前密码" prop="current_password">
      <el-input
        v-model="form.current_password"
        type="password"
        show-password
        autocomplete="current-password"
        placeholder="请输入当前密码"
      />
    </el-form-item>
    <el-form-item label="新密码" prop="new_password">
      <el-input
        v-model="form.new_password"
        type="password"
        show-password
        autocomplete="new-password"
        placeholder="8～64 位，需同时包含字母和数字"
      />
    </el-form-item>
    <el-form-item label="确认新密码" prop="confirm_password">
      <el-input
        v-model="form.confirm_password"
        type="password"
        show-password
        autocomplete="new-password"
        placeholder="请再次输入新密码"
      />
    </el-form-item>
    <el-form-item>
      <el-button type="primary" :loading="submitting" @click="submit">
        修改密码
      </el-button>
    </el-form-item>
  </el-form>
</template>

<style scoped>
.password-form {
  max-width: 520px;
}
</style>
