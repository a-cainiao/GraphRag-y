/** SSE 流式对话（fetch-event-source 支持 POST） */
import { EventStreamContentType, fetchEventSource } from '@microsoft/fetch-event-source'
import { API_BASE, http } from './http'
import type { Conversation, MatchedEntity, Reference } from '../types'

export interface StreamHandlers {
  onMeta?: (meta: { conversation_id: number; message_id: number; rewritten_query: string; matched_entities: MatchedEntity[]; low_confidence: boolean }) => void
  onDelta?: (content: string) => void
  onReferences?: (items: Reference[]) => void
  onDone?: (info: { finish_reason: string; latency_ms: number; low_confidence: boolean }) => void
  onError?: (message: string) => void
}

export async function streamChat(
  message: string,
  conversationId: number | null,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  try {
    await fetchEventSource(`${API_BASE}/chat/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, conversation_id: conversationId }),
      signal,
      async onopen(resp) {
        if (resp.ok && resp.headers.get('content-type')?.includes('text/event-stream')) return
        throw new Error(`连接失败（${resp.status}）`)
      },
      onmessage(ev) {
        const data = ev.data ? JSON.parse(ev.data) : {}
        switch (ev.event) {
          case 'meta':
            handlers.onMeta?.(data)
            break
          case 'delta':
            handlers.onDelta?.(data.content)
            break
          case 'references':
            handlers.onReferences?.(data.items || [])
            break
          case 'done':
            handlers.onDone?.(data)
            break
          case 'error':
            handlers.onError?.(data.message || '服务异常')
            break
        }
      },
      onerror(err) {
        handlers.onError?.(err?.message || '网络异常，连接中断')
        throw err // 不自动重试
      },
    })
  } catch (e: any) {
    if (e?.name !== 'AbortError') handlers.onError?.(e?.message || '连接失败')
  }
}

export async function listConversations(): Promise<Conversation[]> {
  const { data } = await http.get('/conversations')
  return data
}

export async function getConversation(id: number) {
  const { data } = await http.get(`/conversations/${id}`)
  return data
}

export async function deleteConversation(id: number) {
  await http.delete(`/conversations/${id}`)
}

export async function submitFeedback(payload: { message_id: number; rating: number; reason?: string; comment?: string }) {
  const { data } = await http.post('/feedback', payload)
  return data
}
