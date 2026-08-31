<template>
  <div class="message-item" :class="msg.role">
    <div class="avatar">{{ msg.role === 'user' ? '我' : 'Ame' }}</div>
    <div class="bubble">
      <div v-if="msg.matchedEntities?.length" class="entities">
        <el-tag v-for="e in msg.matchedEntities" :key="e.id" size="small" type="info" effect="plain">
          {{ e.name }}
        </el-tag>
      </div>
      <div class="content" v-html="renderedContent"></div>
      <div v-if="msg.streaming" class="cursor">▍</div>
      <div v-if="!msg.streaming && msg.role === 'assistant' && msg.references?.length" class="refs">
        <div class="refs-title">参考来源</div>
        <div
          v-for="r in msg.references"
          :key="r.chunk_id"
          class="ref-item"
          @click="$emit('openRef', r)"
        >
          <span class="ref-no">[{{ r.no }}]</span>
          <span class="ref-source">{{ r.document_title }} {{ r.heading_path ? '· ' + r.heading_path : '' }}</span>
          <span class="ref-score">{{ r.cosine != null ? r.cosine.toFixed(2) : '图' }}</span>
        </div>
      </div>
      <FeedbackBar
        v-if="!msg.streaming && msg.role === 'assistant' && msg.id"
        :rating="msg.feedbackRating ?? null"
        @rate="(r: number, reason?: string, comment?: string) => $emit('rate', r, reason, comment)"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import FeedbackBar from './FeedbackBar.vue'
import type { ChatMessage, Reference } from '../types'

const props = defineProps<{ msg: ChatMessage }>()
defineEmits<{ (e: 'rate', rating: number, reason?: string, comment?: string): void; (e: 'openRef', ref: Reference): void }>()

// 渲染：把 [n] 引用标记转为可点击标记；换行转 <br>；简单转义防注入
const renderedContent = computed(() => {
  const valid = new Set((props.msg.references || []).map((r) => r.no))
  let html = ''
  const parts = props.msg.content.split(/(\[\d+\])/g)
  for (const p of parts) {
    const m = p.match(/^\[(\d+)\]$/)
    if (m) {
      if (valid.has(Number(m[1]))) {
        html += `<sup class="cite" data-no="${m[1]}">[${m[1]}]</sup>`
      }
      continue // 无效引用标记直接移除
    }
    html += p.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/\n/g, '<br>')
  }
  return html
})
</script>

<style scoped>
.message-item {
  display: flex;
  gap: 10px;
  margin-bottom: 18px;
}
.message-item.user {
  flex-direction: row-reverse;
}
.avatar {
  flex: none;
  width: 34px;
  height: 34px;
  border-radius: 8px;
  background: #409eff;
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 600;
}
.message-item.user .avatar {
  background: #909399;
}
.bubble {
  max-width: 76%;
  background: #fff;
  border-radius: 10px;
  padding: 10px 14px;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.06);
  position: relative;
}
.message-item.user .bubble {
  background: #e8f3ff;
}
.content {
  font-size: 14px;
  line-height: 1.7;
  word-break: break-word;
  white-space: pre-wrap;
}
:deep(.cite) {
  color: #409eff;
  cursor: pointer;
  margin: 0 1px;
  font-weight: 600;
}
.cursor {
  display: inline-block;
  color: #409eff;
  animation: blink 1s infinite;
}
@keyframes blink {
  50% {
    opacity: 0;
  }
}
.entities {
  margin-bottom: 6px;
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}
.refs {
  margin-top: 10px;
  border-top: 1px dashed #e4e7ed;
  padding-top: 8px;
}
.refs-title {
  font-size: 12px;
  color: #909399;
  margin-bottom: 4px;
}
.ref-item {
  font-size: 12px;
  color: #606266;
  padding: 3px 0;
  cursor: pointer;
  display: flex;
  gap: 6px;
  align-items: baseline;
}
.ref-item:hover .ref-source {
  color: #409eff;
}
.ref-no {
  color: #409eff;
  font-weight: 600;
}
.ref-source {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ref-score {
  color: #c0c4cc;
  font-size: 11px;
}
</style>
