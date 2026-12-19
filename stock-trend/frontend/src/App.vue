<template>
  <el-config-provider :locale="zhCN"><router-view /></el-config-provider>
</template>

<script setup>
import zhCN from 'element-plus/es/locale/lang/zh-cn.mjs'
</script>
