<template>
  <div class="sources">
    <button class="source" :aria-expanded="expanded" @click="expanded = !expanded">
      <BookOpen :size="16" />
      <span>{{ title(current) }}</span>
      <small v-if="items.length > 1">{{ items.length }} 条来源</small>
      <ChevronDown :size="15" :class="{ up: expanded }" />
    </button>
    <section v-if="expanded" ref="panel" class="excerpt" tabindex="-1" aria-label="引用原文">
      <div v-if="items.length > 1" class="choices" aria-label="选择来源">
        <button
          v-for="item of items" :key="item.no" :title="title(item)"
          :aria-label="'来源 ' + item.no" :aria-pressed="item.no === current.no" @click="selected = item.no"
        >[{{ item.no }}]</button>
      </div>
      <strong>{{ title(current) }}</strong>
      <div class="quote">{{ current.content || '当前来源已不可用。' }}</div>
      <details v-if="current.rrf != null">
        <summary>检索详情</summary>
        <span v-if="current.cosine != null">余弦相似度 {{ current.cosine.toFixed(3) }}</span>
        <span>RRF {{ current.rrf.toFixed(4) }}</span>
        <span v-if="current.via_graph">图路径召回</span>
      </details>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { BookOpen, ChevronDown } from 'lucide-vue-next'
import type { Reference } from '../types'

const props = defineProps<{ items: Reference[] }>()
const selected = ref<number>()
const current = computed(() => props.items.find(item => item.no === selected.value) ?? props.items[0])
const expanded = ref(false)
const panel = ref<HTMLElement>()

function title(item: Reference) {
  return [item.document_title, item.heading_path].filter(Boolean).join(' · ') || `引用 ${item.no}`
}

async function reveal(no: number) {
  selected.value = no
  expanded.value = true
  await nextTick()
  panel.value?.focus({ preventScroll: true })
  panel.value?.scrollIntoView({ block: 'nearest' })
}

defineExpose({ reveal })
</script>

<style scoped>
.sources { margin-top: 14px; font-size: 13px; }
button { display: inline-flex; align-items: center; padding: 8px 11px; border: 1px solid var(--ame-border); border-radius: 10px; color: var(--ame-brand); background: var(--ame-surface); font: inherit; cursor: pointer; gap: 8px; }
button:hover, button[aria-expanded=true], button[aria-pressed=true] { background: var(--ame-tint); }
.source { max-width: 100%; }
.source span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.source svg, small { flex-shrink: 0; }
small { font-size: 12px; color: var(--ame-muted); }
.up { transform: rotate(180deg); }
.excerpt { margin-top: 10px; padding: 12px 16px; border-left: 3px solid var(--ame-brand); line-height: 1.8; background: var(--ame-bg); border-radius: 0 10px 10px 0; overflow-wrap: anywhere; }
.choices { display: flex; gap: 5px; flex-wrap: wrap; margin-bottom: 7px; }
.choices button { padding: 4px 9px; }
.quote { margin-top: 6px; overflow: auto; max-height: min(42vh, 340px); white-space: pre-wrap; }
details { margin-top: 9px; color: var(--ame-muted); font-size: 12px; }
summary { cursor: pointer; }
details span { display: inline-block; margin-right: 15px; }
@media (pointer: coarse) { button { min-height: 44px; min-width: 44px; } }
</style>
