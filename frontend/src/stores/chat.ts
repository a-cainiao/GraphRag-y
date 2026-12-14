import { defineStore } from 'pinia'
import { reactive, ref } from 'vue'
import {
  ChatError, deleteConversation, getConversation, listConversations,
  renameConversation, streamChat, submitFeedback,
} from '../api/chat'
import type { ChatMessage, Conversation } from '../types'

const PAGE_SIZE = 40

export const useChatStore = defineStore('chat', () => {
  const conversations = ref<Conversation[]>([])
  const search = ref('')
  const initializing = ref(true)
  const loadingList = ref(false)
  const more = ref(false)
  const listError = ref(false)
  const conversationId = ref<number | null>(null)
  const messages = ref<ChatMessage[]>([])
  const loadingDetail = ref(false)
  const detailError = ref(false)
  const sending = ref(false)

  // 列表、详情和生成任务各自保留一个请求，切换会话后旧回调不能写入新会话。
  let listRequest: AbortController | undefined
  let detailRequest: AbortController | undefined
  let stream: AbortController | undefined

  async function loadConversations(append = false) {
    listRequest?.abort()
    const request = listRequest = new AbortController()
    loadingList.value = true
    listError.value = false
    const offset = append ? conversations.value.length : 0
    try {
      const rows = await listConversations(search.value.trim(), offset, PAGE_SIZE, request.signal)
      if (request.signal.aborted) return
      conversations.value = append ? conversations.value.concat(rows) : rows
      more.value = rows.length === PAGE_SIZE
    } catch {
      if (!request.signal.aborted) listError.value = true
    } finally {
      if (!request.signal.aborted) {
        loadingList.value = false
        initializing.value = false
      }
    }
  }

  function stop() {
    if (!stream) return
    stream.abort()
    stream = undefined
    sending.value = false
    const last = messages.value[messages.value.length - 1]
    if (last?.status === 'streaming') last.status = 'cancelled'
    void loadConversations()
  }

  function newConversation() {
    stop()
    detailRequest?.abort()
    conversationId.value = null
    messages.value = []
    loadingDetail.value = false
    detailError.value = false
  }

  async function openConversation(id: number) {
    newConversation()
    conversationId.value = id
    const request = detailRequest = new AbortController()
    loadingDetail.value = true
    try {
      const detail = await getConversation(id, request.signal)
      if (request.signal.aborted) return
      messages.value = detail.messages.map((m) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        status: m.status ?? 'complete',
        references: m.low_confidence ? [] : (m.references ?? []),
        lowConfidence: m.low_confidence,
        feedbackRating: m.feedback_rating,
      }))
    } catch {
      if (!request.signal.aborted) detailError.value = true
    } finally {
      if (!request.signal.aborted) loadingDetail.value = false
    }
  }

  async function rename(id: number, title: string) {
    await renameConversation(id, title)
    const row = conversations.value.find(c => c.id === id)
    if (row) row.title = title
    if (search.value) await loadConversations()
  }

  async function removeConversation(id: number) {
    if (conversationId.value === id) stop()
    await deleteConversation(id)
    if (conversationId.value === id) newConversation()
    conversations.value = conversations.value.filter(c => c.id !== id)
  }

  async function send(text: string) {
    // 首次加载列表会签发访客 Cookie。避免并发发送首问时生成两个访客身份。
    if (!text.trim() || initializing.value || sending.value || loadingDetail.value || detailError.value) return
    const isNew = conversationId.value == null
    sending.value = true
    messages.value.push({ id: null, role: 'user', content: text, status: 'complete' })
    const assistant = reactive<ChatMessage>({
      id: null, role: 'assistant', content: '', status: 'streaming', feedbackRating: null,
    })
    messages.value.push(assistant)
    const request = stream = new AbortController()
    try {
      await streamChat(text, conversationId.value, {
        onMeta(meta) {
          conversationId.value = meta.conversation_id
          assistant.id = meta.message_id
          assistant.matchedEntities = meta.matched_entities
          assistant.rewrittenQuery = meta.rewritten_query
          assistant.lowConfidence = meta.low_confidence
        },
        onDelta(content) {
          assistant.content += content
        },
        onReferences(items) {
          assistant.references = items
        },
        onDone(info) {
          // 服务端会在流结束时校正引用，以最终版本为准。
          assistant.content = info.content ?? assistant.content
          assistant.lowConfidence = info.low_confidence
          assistant.status = 'complete'
        },
      }, request.signal)
    } catch (error) {
      if (request.signal.aborted || assistant.status === 'complete') return
      assistant.status = 'failed'
      assistant.error = error instanceof ChatError ? error.message : '网络连接中断，请检查网络后重试。'
    } finally {
      if (stream === request) {
        stream = undefined
        sending.value = false
        if (isNew) void loadConversations()
      }
    }
  }

  async function rate(message: ChatMessage, rating: number, reason?: string, comment?: string) {
    if (!message.id) return
    await submitFeedback({ message_id: message.id, rating, reason, comment })
    message.feedbackRating = rating
  }

  return {
    conversations, initializing, loadingList, search, more, listError, conversationId, messages,
    loadingDetail, detailError, sending, loadConversations, newConversation,
    openConversation, rename, removeConversation, send, stop, rate,
  }
})
