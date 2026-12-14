<template>
  <div v-if="msg.role === 'user'" class="question" aria-label="我的问题">{{ msg.content }}</div>
  <article v-else class="answer" aria-label="Ame 客服助手的回答">
    <header><AmeLogo :size="25" />Ame 客服助手</header>
    <div v-if="msg.content" class="body" @click="followCitation" v-html="html"></div>
    <div v-if="msg.status === 'streaming'" class="status" role="status">
      <template v-if="live">
        <LoaderCircle :size="16" class="loading" />{{ msg.content ? '正在生成回答' : '正在查找相关资料' }}
      </template>
      <template v-else>这条回答尚未完成。<button @click="$emit('refresh')">刷新查看</button></template>
    </div>
    <template v-else>
      <div v-if="msg.status === 'failed'" class="status failed" role="alert">
        <CircleAlert :size="16" />{{ msg.error || '回答未能完成，请重试。' }}
      </div>
      <div v-else-if="msg.status === 'cancelled'" class="status" role="status">已停止生成</div>
      <ReferencePanel v-else-if="sources.length" ref="panel" :items="sources" />
      <footer class="actions">
        <FeedbackBar v-if="msg.id && msg.status === 'complete'" :message="msg" />
        <button v-if="msg.content" @click="copy"><Copy :size="15" />复制</button>
        <button v-if="retryable" :disabled="busy" @click="$emit('retry')">
          <RotateCcw :size="15" />{{ msg.status === 'complete' ? '重新提问' : '重试' }}
        </button>
      </footer>
    </template>
  </article>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { CircleAlert, Copy, LoaderCircle, RotateCcw } from 'lucide-vue-next'
import { renderAnswer } from './answerMarkdown'
import AmeLogo from './AmeLogo.vue'
import FeedbackBar from './FeedbackBar.vue'
import ReferencePanel from './ReferencePanel.vue'
import type { ChatMessage } from '../types'

const props = defineProps<{ msg: ChatMessage; busy: boolean; retryable: boolean; live: boolean }>()
defineEmits<{ retry: []; refresh: [] }>()
const panel = ref<InstanceType<typeof ReferencePanel>>()
const sources = computed(() => props.msg.status === 'complete' && !props.msg.lowConfidence ? props.msg.references ?? [] : [])
const html = computed(() => renderAnswer(props.msg.content, sources.value))

function followCitation(event: MouseEvent) {
  const cite = (event.target as HTMLElement).closest<HTMLButtonElement>('button.cite')
  if (cite) panel.value?.reveal(Number(cite.dataset.no))
}

async function copy() {
  try {
    await navigator.clipboard.writeText(props.msg.content)
    ElMessage.success('回答已复制')
  } catch {
    ElMessage.warning('浏览器无法访问剪贴板，请选择回答内容后手动复制。')
  }
}
</script>

<style scoped>
.question, .answer { font-size: var(--chat-size); line-height: 1.85; overflow-wrap: anywhere; }
.question { white-space: pre-wrap; margin: 0 0 26px auto; width: fit-content; max-width: 90%; background: var(--ame-tint); border-radius: 17px 17px 4px; padding: 10px 17px; }
.answer + .question { margin-top: 34px; }
header { display: flex; align-items: center; gap: 9px; font-size: 14px; font-weight: 600; margin-bottom: 12px; }
.body { letter-spacing: .01em; }
.body :deep(p) { margin: .7em 0; }
.body :deep(h1), .body :deep(h2), .body :deep(h3), .body :deep(h4) { margin: 1em 0 .5em; font-size: 1.12em; font-weight: 600; }
.body :deep(strong) { font-weight: 600; }
.body :deep(a) { color: var(--ame-brand); text-underline-offset: 3px; }
.body :deep(ul), .body :deep(ol) { padding-left: 1.6em; margin: .5em 0; }
.body :deep(li) { margin: .25em 0; }
.body :deep(blockquote) { margin: .7em 0; padding-left: 16px; color: var(--ame-muted); border-left: 3px solid var(--ame-border); }
.body :deep(code) { font: .94em/1.7 Consolas, monospace; padding: .1em .3em; background: var(--ame-bg); border-radius: 4px; }
.body :deep(pre) { padding: 14px 16px; background: var(--ame-bg); border: 1px solid var(--ame-border); border-radius: 10px; overflow-x: auto; }
.body :deep(pre code) { padding: 0; }
.body :deep(table) { display: block; overflow-x: auto; border-collapse: collapse; font-size: .935em; }
.body :deep(th), .body :deep(td) { padding: 6px 10px; border: 1px solid var(--ame-border); }
.body :deep(th) { background: var(--ame-bg); }
.body :deep(.cite) { font: inherit; font-size: .8em; font-weight: 600; border: none; padding: 0 6px; margin: 0 3px; border-radius: 6px; color: var(--ame-brand); background: var(--ame-tint); cursor: pointer; vertical-align: 1px; }
.body :deep(.cite:hover) { color: white; background: var(--ame-solid); }
.status, .actions { display: flex; gap: 8px; align-items: center; margin-top: 12px; font-size: 13px; color: var(--ame-muted); }
.status.failed { color: var(--el-color-danger); }
.loading { animation: spin 1.1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .loading { animation: none; } }
.actions { flex-wrap: wrap; gap: 3px; margin-left: -8px; }
.actions :deep(button), .status button { display: inline-flex; justify-content: center; align-items: center; gap: 6px; padding: 6px 8px; border: none; color: inherit; background: none; font: inherit; cursor: pointer; border-radius: 9px; }
.actions :deep(button:hover:not(:disabled)), .actions :deep(button[aria-pressed=true]), .status button { background: var(--ame-tint); color: var(--ame-brand); }
.actions :deep(button:disabled) { cursor: default; }
@media (pointer: coarse) {
  .actions :deep(button), .status button { min-height: 44px; }
  .body :deep(.cite) { min-height: 32px; min-width: 32px; }
}
</style>
