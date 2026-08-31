<template>
  <el-drawer :model-value="!!reference" title="引用详情" size="420px" @close="$emit('close')">
    <template v-if="reference">
      <div class="meta">
        <div class="doc">
          <el-tag size="small">{{ reference.document_title }}</el-tag>
        </div>
        <div class="path">{{ reference.heading_path || '（无标题）' }}</div>
        <div class="scores">
          <span>余弦 {{ reference.cosine != null ? reference.cosine.toFixed(3) : '—' }}</span>
          <span>RRF {{ reference.rrf.toFixed(4) }}</span>
          <el-tag v-if="reference.via_graph" size="small" type="warning" effect="plain">图路径召回</el-tag>
        </div>
      </div>
      <el-divider />
      <div class="content">{{ reference.content }}</div>
    </template>
  </el-drawer>
</template>

<script setup lang="ts">
import type { Reference } from '../types'

defineProps<{ reference: Reference | null }>()
defineEmits<{ (e: 'close'): void }>()
</script>

<style scoped>
.doc {
  margin-bottom: 8px;
}
.path {
  font-size: 13px;
  color: #606266;
  margin-bottom: 8px;
}
.scores {
  display: flex;
  gap: 14px;
  font-size: 12px;
  color: #909399;
  align-items: center;
}
.content {
  font-size: 14px;
  line-height: 1.8;
  white-space: pre-wrap;
  background: #f8f9fb;
  padding: 12px;
  border-radius: 8px;
}
</style>
