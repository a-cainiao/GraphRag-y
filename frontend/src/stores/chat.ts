/** 对话状态：会话列表、消息、SSE 发送、反馈 */
import { defineStore } from 'pinia'
import { reactive } from 'vue'
import { deleteConversation, listConversations, streamChat, submitFeedback } from '../api/chat'
import { getConversation } from '../api/chat'
import type { ChatMessage, Conversation } from '../types'

export const useChatStore = defineStore('chat', {
  state: () => ({
    conversations: [] as Conversation[],
    conversationId: null as number | null,
    messages: [] as ChatMessage[],
    sending: false,
    abortController: null as AbortController | null,
  }),

  actions: {
    async loadConversations() {
      this.conversations = await listConversations()
    },

    newConversation() {
      this.conversationId = null
      this.messages = []
    },

    async openConversation(id: number) {
      this.conversationId = id
      const detail = await getConversation(id)
      this.messages = detail.messages.map((m: any) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        references: (m.retrieval_context?.chunks || []).map((c: any, i: number) => ({
          no: i + 1,
          chunk_id: c.chunk_id,
          document_id: 0,
          document_title: '',
          heading_path: '',
          content: '',
          rrf: c.rrf,
          cosine: c.cosine,
          via_graph: c.via_graph,
        })),
        lowConfidence: m.low_confidence,
      }))
    },

    async removeConversation(id: number) {
      await deleteConversation(id)
      if (this.conversationId === id) this.newConversation()
      await this.loadConversations()
    },

    async send(text: string) {
      if (!text.trim() || this.sending) return
      this.sending = true
      this.messages.push({ id: null, role: 'user', content: text })
      // 必须是 reactive 代理：SSE 回调持有此引用持续改写 content，
      // 若是原始对象则绕过 proxy 拦截，流式期间界面不会重渲染
      const assistant: ChatMessage = reactive({
        id: null,
        role: 'assistant',
        content: '',
        streaming: true,
        feedbackRating: null,
      })
      this.messages.push(assistant)
      this.abortController = new AbortController()

      await streamChat(
        text,
        this.conversationId,
        {
          onMeta: (meta) => {
            this.conversationId = meta.conversation_id
            assistant.id = meta.message_id
            assistant.matchedEntities = meta.matched_entities
            assistant.rewrittenQuery = meta.rewritten_query
            assistant.lowConfidence = meta.low_confidence
          },
          onDelta: (content) => {
            assistant.content += content
          },
          onReferences: (items) => {
            assistant.references = items
          },
          onDone: () => {
            assistant.streaming = false
          },
          onError: (message) => {
            assistant.content = assistant.content || `抱歉，服务出了点问题：${message}`
            assistant.streaming = false
          },
        },
        this.abortController.signal,
      )
      assistant.streaming = false
      this.sending = false
      await this.loadConversations()
    },

    stop() {
      this.abortController?.abort()
      this.sending = false
      const last = this.messages[this.messages.length - 1]
      if (last?.streaming) last.streaming = false
    },

    async rate(message: ChatMessage, rating: number, reason?: string, comment?: string) {
      if (!message.id) return
      await submitFeedback({ message_id: message.id, rating, reason, comment })
      message.feedbackRating = rating
    },
  },
})
