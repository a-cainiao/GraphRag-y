<template>
  <div class="chat-page" :style="{ '--chat-size': fontSize + 'px' }">
    <header class="bar">
      <button class="icon" aria-label="切换对话记录" :aria-expanded="mobile ? drawer : !collapsed" @click="toggleHistory">
        <Menu v-if="mobile" :size="21" />
        <PanelLeftOpen v-else-if="collapsed" :size="19" />
        <PanelLeftClose v-else :size="19" />
      </button>
      <div class="brand"><AmeLogo :size="32" />Ame</div>
      <span class="label">智能客服</span>
      <div class="tools">
        <button v-if="mobile || collapsed" class="icon" title="新建对话" aria-label="新建对话" @click="start">
          <SquarePen :size="18" />
        </button>
        <el-dropdown trigger="click" @command="setFont">
          <button class="icon" aria-label="设置对话字号" title="对话字号"><Type :size="18" /></button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item v-for="n of [14, 15, 16, 18]" :key="n" :command="n">
                {{ n }} px <Check v-if="n === fontSize" :size="14" style="margin-left: 8px" />
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <ThemeSwitch />
        <router-link to="/admin" class="admin" aria-label="管理后台" title="管理后台">
          <LayoutDashboard :size="17" /><span>管理后台</span>
        </router-link>
      </div>
    </header>
    <div class="workspace">
      <el-drawer v-if="mobile" v-model="drawer" direction="ltr" title="对话记录" size="min(86vw, 320px)" class="history-drawer">
        <ConversationList @open="open" @new="start" />
      </el-drawer>
      <aside v-else v-show="!collapsed">
        <ConversationList @open="open" @new="start" />
      </aside>
      <main>
        <div ref="scroller" class="scroll" @scroll.passive="trackPosition">
          <div v-if="store.loadingDetail" class="notice" role="status">正在加载对话…</div>
          <div v-else-if="store.detailError" class="notice" role="alert">
            未能加载这段对话。
            <button @click="reload">重新加载</button>
            <button @click="start">新建对话</button>
          </div>
          <section v-else-if="!store.messages.length" class="welcome">
            <div class="greeting">
              <AmeLogo :size="48" />
              <h1>你好，想了解 Ame 的哪项功能？</h1>
              <p>试试这些问题，或直接输入你想了解的内容。</p>
              <button v-for="item in suggestions" :key="item.text" class="suggestion" :disabled="store.initializing" @click="ask(item.text)">
                <component :is="item.icon" :size="19" /><span>{{ item.text }}</span><ArrowUpRight :size="17" />
              </button>
            </div>
          </section>
          <div v-else class="thread" aria-label="对话消息">
            <MessageItem
              v-for="(msg, i) in store.messages" :key="i"
              :msg="msg" :busy="store.sending" :live="store.sending && i === store.messages.length - 1"
              :retryable="store.messages[i - 1]?.role === 'user'"
              @retry="ask(store.messages[i - 1].content)" @refresh="reload"
            />
          </div>
        </div>
        <div class="bottom">
          <button v-if="!pinned && store.messages.length" class="jump" @click="toLatest">
            <ArrowDown :size="16" />回到最新
          </button>
          <form class="composer" @submit.prevent="ask()">
            <textarea
              ref="editor" v-model="input" aria-label="输入你的问题" rows="1" maxlength="4000"
              :disabled="store.loadingDetail || store.detailError"
              :placeholder="store.messages.length ? '继续提问…' : '输入你的问题…'"
              @keydown.enter="onEnter"
            ></textarea>
            <button v-if="store.sending" key="stop" type="button" class="send" @click="store.stop()">
              <Square :size="13" fill="currentColor" />停止
            </button>
            <button v-else key="send" class="send" type="submit" :disabled="!input.trim() || blocked">
              <ArrowUp :size="18" />发送
            </button>
          </form>
          <div class="hint">
            <span v-if="input.length > 3700" role="status">{{ input.length }} / 4000</span>
            <span v-else class="shortcut">Enter 发送，Shift + Enter 换行</span>
            <span>AI 生成的回答仅供参考，请核对来源。</span>
          </div>
        </div>
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ElDrawer, ElDropdown, ElDropdownItem, ElDropdownMenu } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  ArrowDown, ArrowUp, ArrowUpRight, Bot, Check, Compass, Handshake, LayoutDashboard,
  Menu, PanelLeftClose, PanelLeftOpen, Square, SquarePen, Type,
} from 'lucide-vue-next'
import AmeLogo from '../components/AmeLogo.vue'
import ThemeSwitch from '../components/ThemeSwitch.vue'
import ConversationList from '../components/ConversationList.vue'
import MessageItem from '../components/MessageItem.vue'
import { useChatStore } from '../stores/chat'

const suggestions = [
  { icon: Handshake, text: '如何在华董汇发布资源？' },
  { icon: Bot, text: '开启分身托管后会发生什么？' },
  { icon: Compass, text: '怎么找到附近的同好？' },
]
const store = useChatStore()
const blocked = computed(() => store.initializing || store.loadingDetail || store.detailError)
const input = ref('')
const editor = ref<HTMLTextAreaElement>()
const scroller = ref<HTMLElement>()
const pinned = ref(true)
const drawer = ref(false)
const collapsed = ref(false)
const viewport = window.matchMedia('(max-width: 760px)')
const mobile = ref(viewport.matches)
const savedSize = Number(localStorage.getItem('ame-chat-size'))
const fontSize = ref([14, 15, 16, 18].includes(savedSize) ? savedSize : 15)
let frame = 0

function setFont(size: number) {
  fontSize.value = size
  localStorage.setItem('ame-chat-size', String(size))
}

function resize() {
  mobile.value = viewport.matches
  drawer.value = false
}

function toggleHistory() {
  if (mobile.value) drawer.value = !drawer.value
  else collapsed.value = !collapsed.value
}

onMounted(() => {
  viewport.addEventListener('change', resize)
  void store.loadConversations()
  toLatest()
})

onBeforeUnmount(() => {
  viewport.removeEventListener('change', resize)
  cancelAnimationFrame(frame)
  store.stop()
})

function trackPosition() {
  const el = scroller.value
  if (el) pinned.value = el.scrollHeight - el.scrollTop - el.clientHeight < 48
}

function toLatest() {
  pinned.value = true
  cancelAnimationFrame(frame)
  frame = requestAnimationFrame(() => {
    const el = scroller.value
    if (el && pinned.value) el.scrollTop = el.scrollHeight
  })
}

// 上滑阅读时保留位置。逐字更新仅观察最后一条消息。
const last = computed(() => store.messages[store.messages.length - 1])
watch([() => last.value?.content, () => last.value?.status, () => store.messages.length, fontSize], () => {
  if (pinned.value) toLatest()
}, { flush: 'post' })

watch(input, () => {
  const el = editor.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = el.scrollHeight + 'px'
}, { flush: 'post' })

function start() {
  drawer.value = false
  input.value = ''
  store.newConversation()
  toLatest()
  if (!mobile.value) nextTick(() => editor.value?.focus())
}

function open(id: number) {
  drawer.value = false
  if (id === store.conversationId && !store.detailError) return
  input.value = ''
  pinned.value = true
  void store.openConversation(id)
}

function reload() {
  if (store.conversationId != null && !store.sending) void store.openConversation(store.conversationId)
}

function onEnter(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229 || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return
  event.preventDefault()
  ask()
}

function ask(question?: string) {
  const text = (question ?? input.value).trim()
  if (!text || store.sending || blocked.value) return
  if (!question) input.value = ''
  void store.send(text)
  toLatest()
  if (!mobile.value) editor.value?.focus()
}
</script>

<style scoped>
.chat-page { display: flex; flex-direction: column; height: 100%; height: 100dvh; background: var(--ame-surface); }
.bar, .brand, .tools, .admin, button, .workspace, .composer, .hint { display: flex; align-items: center; }
button, .admin { color: inherit; background: none; border: 0; border-radius: 10px; cursor: pointer; font: inherit; justify-content: center; gap: 7px; padding: 0; text-decoration: none; }
button:hover:not(:disabled), .admin:hover { color: var(--ame-brand); background: var(--ame-tint); }
button:disabled { cursor: default; }
.bar { min-height: 66px; gap: 13px; padding: 0 24px 0 16px; border-bottom: 1px solid var(--ame-border); }
.brand { gap: 10px; font-size: 22px; font-weight: 700; letter-spacing: -.7px; }
.label { color: var(--ame-muted); border-left: 1px solid var(--ame-border); font-size: 13px; padding-left: 13px; }
.tools { margin-left: auto; gap: 6px; }
.icon, .admin { color: var(--ame-muted); width: 36px; height: 36px; }
.admin { padding: 0 12px; width: auto; margin-left: 6px; border: 1px solid var(--ame-border); font-size: 13px; }
.workspace { flex: 1; min-height: 0; align-items: stretch; }
aside { width: clamp(230px, 20vw, 282px); border-right: 1px solid var(--ame-border); }
:deep(.history-drawer .el-drawer__body) { padding: 0; }
:deep(.history-drawer .el-drawer__header) { padding: 17px 20px; margin: 0; color: var(--ame-text); }
main { flex: 1; min-width: 0; display: flex; flex-direction: column; --gutter: clamp(28px, 5vw, 58px); }
.scroll { overflow: auto; flex: 1; overscroll-behavior: contain; }
.thread, .bottom, .welcome { margin: 0 auto; width: min(100% - 2 * var(--gutter), 760px); }
.thread { padding: 38px 0 30px; }
.welcome, .notice { display: flex; align-items: center; justify-content: center; min-height: 100%; gap: 6px; padding: 32px 0; }
.notice { color: var(--ame-muted); flex-wrap: wrap; }
.notice button { color: var(--ame-brand); padding: 6px 10px; }
.greeting { width: min(100%, 486px); }
h1 { font-size: clamp(22px, 2.1vw, 29px); line-height: 1.45; font-weight: 650; margin: 20px 0 8px; letter-spacing: -.6px; }
.greeting p { margin: 0 0 26px; color: var(--ame-muted); }
.suggestion { gap: 14px; text-align: left; width: 100%; padding: 15px 18px; font-size: var(--chat-size); border: 1px solid var(--ame-border); border-radius: 14px; margin-top: 11px; transition: background .15s, border-color .15s; }
.suggestion:hover { border-color: color-mix(in srgb, var(--ame-brand) 36%, var(--ame-border)); }
.suggestion svg { color: var(--ame-brand); flex-shrink: 0; }
.suggestion svg:last-child { color: var(--ame-muted); margin-left: auto; }
.bottom { position: relative; padding: 8px 0 max(14px, env(safe-area-inset-bottom)); }
.jump { position: absolute; left: 50%; transform: translateX(-50%); bottom: calc(100% + 8px); color: var(--ame-brand); background: var(--ame-surface); padding: 8px 14px; border-radius: 24px; border: 1px solid var(--ame-border); box-shadow: 0 3px 12px #142c3714; font-size: 13px; white-space: nowrap; }
.composer { gap: 12px; align-items: flex-end; padding: 12px 13px 12px 18px; border: 1px solid color-mix(in srgb, var(--ame-brand) 22%, var(--ame-border)); border-radius: 19px; box-shadow: 0 3px 18px #143f4610; }
.composer:focus-within { border-color: var(--ame-brand); box-shadow: 0 0 0 3px var(--ame-tint); }
textarea { flex: 1; background: none; color: var(--ame-text); min-width: 0; min-height: 40px; max-height: min(160px, 25dvh); padding: 8px 0; resize: none; border: none; outline: 0; font-size: var(--chat-size); line-height: 24px; }
textarea::placeholder, .hint { color: var(--ame-muted); }
.send { min-height: 40px; width: 82px; border-radius: 12px; font-weight: 500; color: white; background: var(--ame-solid); }
.send:hover:not(:disabled) { color: white; background: color-mix(in srgb, var(--ame-solid), black 12%); }
.send:disabled { opacity: .55; }
.hint { font-size: 12px; justify-content: space-between; gap: 6px; margin-top: 11px; padding: 0 5px; }
@media (max-width: 760px) {
  .bar { min-height: 57px; padding: 0 9px; gap: 5px; }
  .brand { font-size: 20px; gap: 7px; }
  .label, .shortcut, .admin span { display: none; }
  .tools { gap: 0; }
  .admin { margin: 0; border: none; width: 36px; padding: 0; }
  main { --gutter: 16px; }
  .thread { padding: 22px 0; }
  .greeting { padding: 0 4px; }
  .suggestion { padding: 13px; gap: 9px; }
  .bottom { padding-bottom: max(10px, env(safe-area-inset-bottom)); }
  .composer { padding: 9px 9px 9px 14px; gap: 8px; }
  .hint { justify-content: center; margin-top: 9px; font-size: 11px; }
  textarea { font-size: max(16px, var(--chat-size)); }
  .send { width: 72px; gap: 4px; }
}
@media (pointer: coarse) {
  .send, .icon, .admin, .tools :deep(.appearance) { min-height: 44px; min-width: 40px; }
  textarea { min-height: 44px; padding-block: 10px; }
}
@media (max-width: 360px) {
  .brand :deep(svg) { display: none !important; }
}
</style>
