<template>
  <div style="display:flex;align-items:center;justify-content:center;min-height:100vh">
    <el-result icon="warning" title="无权访问" sub-title="当前账号不是学生角色，无法使用本端功能">
      <template #extra>
        <el-button type="primary" @click="$router.push({ name: 'login' })">返回登录</el-button>
      </template>
    </el-result>
  </div>
</template>