/** 对话请求与流式事件。历史接口和流式接口使用同一访客 Cookie。 */
import { EventStreamContentType, fetchEventSource } from '@microsoft/fetch-event-source'
import { API_BASE, http } from './http'
import type { Conversation, ConversationDetail, MatchedEntity, Reference } from '../types'

interface StreamHandlers {
  onMeta(meta: { conversation_id: number; message_id: number; rewritten_query: string; matched_entities: MatchedEntity[]; low_confidence: boolean }): void
  onDelta(content: string): void
  onReferences(items: Reference[]): void
  onDone(info: { content: string; low_confidence: boolean }): void
}

export class ChatError extends Error {}

export async function streamChat(
  message: string,
  conversationId: number | null,
  handlers: StreamHandlers,
  signal: AbortSignal,
): Promise<void> {
  let finished = false
  await fetchEventSource(`${API_BASE}/chat/stream`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, conversation_id: conversationId }),
    signal,
    // 恢复标签页时重发 POST 会生成重复问答。
    openWhenHidden: true,
    async onopen(resp) {
      if (resp.ok && resp.headers.get('content-type')?.includes(EventStreamContentType)) return
      if (resp.status === 404) throw new ChatError('找不到这段对话，请新建对话。')
      if (resp.status === 429) throw new ChatError('提问太频繁了，请稍后重试。')
      throw new ChatError('暂时无法连接客服，请稍后重试。')
    },
    onmessage(event) {
      if (signal.aborted || finished || !event.data) return
      const data = JSON.parse(event.data)
      switch (event.event) {
        case 'meta':
          handlers.onMeta(data)
          break
        case 'delta':
          handlers.onDelta(data.content)
          break
        case 'references':
          handlers.onReferences(data.items || [])
          break
        case 'done':
          finished = true
          handlers.onDone(data)
          break
        case 'error':
          throw new ChatError(data.message || '回答生成失败，请稍后重试。')
      }
    },
    onclose() {
      if (!finished) throw new ChatError('连接已中断，回答可能不完整。')
    },
    onerror(error) {
      throw error
    },
  })
}

export async function listConversations(q: string, offset: number, limit: number, signal: AbortSignal) {
  const { data } = await http.get<Conversation[]>('/conversations', {
    params: { q: q || undefined, offset, limit }, signal,
  })
  return data
}

export async function getConversation(id: number, signal: AbortSignal) {
  const { data } = await http.get<ConversationDetail>(`/conversations/${id}`, { signal })
  return data
}

export async function renameConversation(id: number, title: string) {
  await http.patch(`/conversations/${id}`, { title })
}

export async function deleteConversation(id: number) {
  await http.delete(`/conversations/${id}`)
}

export async function submitFeedback(payload: { message_id: number; rating: number; reason?: string; comment?: string }) {
  await http.post('/feedback', payload)
}
