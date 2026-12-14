<template>
  <div v-loading="loading" class="ops-list">
    <div v-if="error" class="ops-inline-error" role="alert">{{ error }}<el-button @click="emit('load', 1)">重新加载</el-button></div>
    <template v-else-if="total">
      <slot />
      <div class="ops-pager">
        <span>共 {{ total }} 条</span>
        <el-pagination v-if="total > size" size="small" background :pager-count="5" layout="prev, pager, next" :current-page="current" :page-size="size" :total="total" @current-change="emit('load', $event)" />
      </div>
    </template>
    <div v-else class="ops-empty"><slot v-if="!loading" name="empty">暂无数据</slot></div>
  </div>
</template>
<script setup lang="ts">
import { ElButton, ElPagination, ElLoadingDirective as vLoading } from 'element-plus'
defineProps<{ loading: boolean; current: number; size: number; total: number; error: string }>()
const emit = defineEmits<{load: [page: number]}>()
</script>
