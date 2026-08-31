<template>
  <div class="chat-page">
    <ConversationList
      :conversations="store.conversations"
      :current-id="store.conversationId"
      @open="store.openConversation"
      @new="store.newConversation"
      @remove="onRemove"
    />
    <div class="chat-main">
      <div class="chat-header">
        <div class="title">Ame 智能客服</div>
        <div class="sub">基于知识图谱增强检索 · 回答附引用来源</div>
        <el-link class="admin-link" type="primary" href="/admin/login">管理后台</el-link>
      </div>
      <div ref="scrollRef" class="messages">
        <div v-if="!store.messages.length" class="welcome">
          <div class="logo">Ame</div>
          <div class="hint">你好！我是 Ame 客服助手，可以问我产品功能、分身玩法、华董汇资源对接等问题～</div>
          <div class="quick">
            <el-button v-for="q in quickQuestions" :key="q" size="small" round @click="ask(q)">{{ q }}</el-button>
          </div>
        </div>
        <MessageItem
          v-for="(msg, i) in store.messages"
          :key="i"
          :msg="msg"
          @rate="(rating, reason, comment) => store.rate(msg, rating, reason, comment)"
          @open-ref="activeRef = $event"
        />
      </div>
      <div class="composer">
        <el-input
          v-model="input"
          type="textarea"
          :rows="2"
          placeholder="输入你的问题，Enter 发送，Shift+Enter 换行"
          :disabled="store.sending"
          @keydown.enter.exact.prevent="ask(input)"
        />
        <div class="actions">
          <el-button v-if="store.sending" @click="store.stop()">停止</el-button>
          <el-button v-else type="primary" :disabled="!input.trim()" @click="ask(input)">发送</el-button>
        </div>
      </div>
    </div>
    <ReferencePanel :reference="activeRef" @close="activeRef = null" />
  </div>
</template>

<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import ConversationList from '../components/ConversationList.vue'
import MessageItem from '../components/MessageItem.vue'
import ReferencePanel from '../components/ReferencePanel.vue'
import { useChatStore } from '../stores/chat'
import type { Reference } from '../types'

const store = useChatStore()
const input = ref('')
const activeRef = ref<Reference | null>(null)
const scrollRef = ref<HTMLElement>()

const quickQuestions = ['华董汇是什么？', '怎么创建 AI 分身？', '什么是漫游社交？', '分身会乱发消息吗？']

onMounted(() => store.loadConversations())

watch(
  () => store.messages.map((m) => m.content).join(''),
  () => nextTick(() => scrollRef.value?.scrollTo({ top: scrollRef.value.scrollHeight })),
)

async function ask(q: string) {
  const text = q.trim()
  if (!text) return
  input.value = ''
  await store.send(text)
}

async function onRemove(id: number) {
  try {
    await ElMessageBox.confirm('删除该会话？', '提示', { type: 'warning' })
  } catch {
    return
  }
  await store.removeConversation(id)
}
</script>

<style scoped>
.chat-page {
  display: flex;
  height: 100%;
}
.chat-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.chat-header {
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
  padding: 14px 24px;
  position: relative;
}
.title {
  font-size: 17px;
  font-weight: 700;
}
.sub {
  font-size: 12px;
  color: #909399;
  margin-top: 2px;
}
.admin-link {
  position: absolute;
  right: 24px;
  top: 18px;
}
.messages {
  flex: 1;
  overflow-y: auto;
  padding: 24px;
}
.welcome {
  text-align: center;
  padding: 60px 0 20px;
}
.logo {
  width: 64px;
  height: 64px;
  border-radius: 16px;
  background: linear-gradient(135deg, #409eff, #7b5cff);
  color: #fff;
  font-size: 20px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 0 auto 14px;
}
.hint {
  color: #606266;
  font-size: 14px;
  margin-bottom: 18px;
}
.quick {
  display: flex;
  gap: 8px;
  justify-content: center;
  flex-wrap: wrap;
}
.composer {
  background: #fff;
  border-top: 1px solid #e4e7ed;
  padding: 14px 24px;
  display: flex;
  gap: 12px;
  align-items: flex-end;
}
.composer :deep(.el-textarea__inner) {
  resize: none;
}
.actions {
  flex: none;
}
</style>
