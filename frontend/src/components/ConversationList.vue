<template>
  <nav class="history" aria-label="对话记录">
    <button class="new" @click="$emit('new')"><SquarePen :size="17" />新建对话</button>
    <label class="search">
      <Search :size="16" />
      <input v-model="store.search" type="search" aria-label="搜索对话" placeholder="搜索对话" maxlength="64" />
    </label>
    <div class="history-scroll" :aria-busy="store.loadingList">
      <section v-for="group in groups" :key="group.label">
        <h2>{{ group.label }}</h2>
        <div v-for="item in group.rows" :key="item.id" class="item" :class="{ active: item.id === store.conversationId }">
          <button
            class="open" :title="item.title" :aria-current="item.id === store.conversationId ? 'page' : undefined"
            @click="$emit('open', item.id)"
          >
            <MessageCircle :size="16" /><span>{{ item.title }}</span>
          </button>
          <el-dropdown trigger="click" placement="bottom-end" @command="(command: string) => manage(item, command)">
            <button class="options" :aria-label="item.title + '的更多操作'"><Ellipsis :size="17" /></button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="rename"><Pencil :size="15" />　重命名</el-dropdown-item>
                <el-dropdown-item command="remove" divided><Trash2 :size="15" />　删除</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </section>
      <p v-if="store.loadingList" role="status">正在加载对话…</p>
      <p v-else-if="store.listError" role="alert">
        未能加载对话
        <button class="more" @click="store.loadConversations()">重新加载</button>
      </p>
      <p v-else-if="!groups.length">{{ store.search.trim() ? '没有匹配的对话' : '对话记录将显示在这里' }}</p>
      <button v-else-if="store.more" class="more" @click="store.loadConversations(true)">加载更多</button>
    </div>
  </nav>
</template>

<script setup lang="ts">
import { computed, watch } from 'vue'
import { ElMessage, ElMessageBox, ElDropdown, ElDropdownItem, ElDropdownMenu } from 'element-plus'
import { Ellipsis, MessageCircle, Pencil, Search, SquarePen, Trash2 } from 'lucide-vue-next'
import { useChatStore } from '../stores/chat'
import type { Conversation } from '../types'

defineEmits<{ new: []; open: [id: number] }>()
const store = useChatStore()

watch(() => store.search, (_, __, cleanup) => {
  const timer = window.setTimeout(() => store.loadConversations(), 250)
  cleanup(() => window.clearTimeout(timer))
})

const groups = computed(() => {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const week = new Date(today)
  week.setDate(week.getDate() - 6)
  const rows: Conversation[][] = [[], [], []]
  for (const item of store.conversations) {
    // SQLite 读出的 UTC 时间可能没有时区标记。
    const raw = item.created_at
    const date = new Date(/Z|[+-]\d\d:\d\d$/i.test(raw) ? raw : raw + 'Z')
    rows[date >= today ? 0 : date >= week ? 1 : 2].push(item)
  }
  return ['今天', '近七天', '更早'].map((label, index) => ({ label, rows: rows[index] })).filter(g => g.rows.length)
})

async function manage(item: Conversation, command: string) {
  try {
    if (command === 'rename') {
      const { value } = await ElMessageBox.prompt('对话标题', '重命名对话', {
        inputValue: item.title, confirmButtonText: '保存', cancelButtonText: '取消',
        inputValidator: (title: string) => !!title?.trim() && title.trim().length <= 64 || '请输入 1 到 64 个字符',
      })
      await store.rename(item.id, value.trim())
    } else if (command === 'remove') {
      await ElMessageBox.confirm(`删除「${item.title}」及其中的全部消息？此操作无法撤销。`, '删除对话', {
        confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning',
      })
      await store.removeConversation(item.id)
      ElMessage.success('对话已删除')
    }
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error('操作失败，请重试。')
  }
}
</script>

<style scoped>
.history { height: 100%; display: flex; flex-direction: column; padding: 22px 13px 0; background: var(--ame-bg); color: var(--ame-muted); }
button, input { background: none; color: inherit; border: none; font: inherit; min-width: 0; }
button { display: inline-flex; align-items: center; justify-content: center; gap: 9px; border-radius: 10px; padding: 0; cursor: pointer; }
button:hover, .item:hover { background: var(--ame-tint); color: var(--ame-brand); }
.new { background: var(--ame-surface); border: 1px solid var(--ame-border); color: var(--ame-text); font-weight: 550; min-height: 43px; margin: 0 3px; box-shadow: 0 2px 4px #112d3405; }
.search { display: flex; align-items: center; gap: 9px; margin: 10px 3px 0; padding: 0 11px; min-height: 39px; border: 1px solid transparent; border-radius: 10px; }
.search:hover, .search:focus-within { border-color: var(--ame-border); background: var(--ame-surface); }
.search:focus-within { border-color: var(--ame-brand); }
input { flex: 1; outline: 0; padding: 0; }
input::placeholder { color: var(--ame-muted); }
.history-scroll { overflow-y: auto; overscroll-behavior: contain; padding: 0 3px 24px; margin-top: 7px; }
h2 { font-size: 12px; font-weight: 500; margin: 19px 10px 7px; }
.item { border-radius: 10px; display: flex; align-items: center; gap: 3px; padding: 0 5px 0 0; margin: 2px 0; }
.item.active { background: var(--ame-tint); color: var(--ame-brand); font-weight: 600; }
.open { padding: 11px 0 11px 11px; justify-content: flex-start; flex: 1; }
.open:hover { background: none; }
.open span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.open svg { flex-shrink: 0; }
.options { width: 30px; height: 32px; color: var(--ame-muted); }
.options:hover { background: var(--ame-surface); }
.more { color: var(--ame-brand); display: flex; margin: 8px auto; padding: 8px 12px; }
p { text-align: center; margin: 26px 0 0; font-size: 13px; }
@media (pointer: coarse) {
  .options, .new, .open { min-height: 44px; }
  .options { width: 40px; }
  input { font-size: 16px; }
}
</style>
