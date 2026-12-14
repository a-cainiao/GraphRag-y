/** 文档 / 图谱 / 统计 / 管理 API */
import { http } from './http'
import type { AdminConversation, AdminMessage, AdminSettings, RetrievalSettings } from '../types'
import type { ChunkRow, DocJob, DocumentRow, EntityDetail, FeedbackRow, GapRow, GraphEdge, GraphNode, StatsOverview } from '../types'

export interface PageParams {
  page: number
  size: number
  q?: string
  status?: string
}
export interface Page<T> { items: T[]; total: number }

// ---------- 文档 ----------
export async function listDocuments(params: PageParams): Promise<Page<DocumentRow>> {
  const { data } = await http.get('/documents', { params })
  return data
}

export async function uploadDocument(file: File) {
  const form = new FormData()
  form.append('file', file)
  const { data } = await http.post('/documents', form, { headers: { 'Content-Type': 'multipart/form-data' } })
  return data
}

export async function scanDocs() {
  const { data } = await http.post('/documents/scan')
  return data
}

export async function getDocumentChunks(id: number, chunkType?: string): Promise<ChunkRow[]> {
  const { data } = await http.get(`/documents/${id}/chunks`, { params: chunkType ? { chunk_type: chunkType } : {} })
  return data
}

export async function reingestDocument(id: number) {
  const { data } = await http.post(`/documents/${id}/reingest`)
  return data
}

export async function deleteDocument(id: number) {
  const { data } = await http.delete(`/documents/${id}`)
  return data
}

export async function getJob(id: number): Promise<DocJob> {
  const { data } = await http.get(`/jobs/${id}`)
  return data
}

export async function listJobs(params: PageParams): Promise<Page<DocJob>> {
  return (await http.get('/jobs', { params })).data
}

export async function retryJob(id: number): Promise<{ job_id: number }> {
  return (await http.post(`/jobs/${id}/retry`)).data
}

// ---------- 图谱 ----------
export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
  seed_ids: number[]
  total_nodes: number
  total_edges: number
}

export async function getGraph(params: { q?: string; entity_type?: string; depth?: number; limit?: number }): Promise<GraphData> {
  const { data } = await http.get('/graph', { params })
  return data
}

export async function listEntities(params: { search?: string; entity_type?: string; page?: number; size?: number }) {
  const { data } = await http.get('/graph/entities', { params })
  return data as { total: number; items: GraphNode[] }
}

export async function getEntity(id: number): Promise<EntityDetail> {
  const { data } = await http.get(`/graph/entities/${id}`)
  return data
}

// ---------- 统计 ----------
export async function getStatsOverview(): Promise<StatsOverview> {
  const { data } = await http.get('/stats/overview')
  return data
}

export async function getGaps(): Promise<{ items: GapRow[] }> {
  const { data } = await http.get('/stats/gaps')
  return data
}

// ---------- 管理 ----------
export async function adminSession(): Promise<{ authenticated: boolean; dev_mode: boolean }> {
  return (await http.get('/admin/session')).data
}

export async function adminLogout() {
  await http.post('/admin/logout')
}

export async function adminLogin(password: string) {
  const { data } = await http.post('/admin/login', { password })
  return data
}

export async function listFeedback(params: { status?: string; rating?: number; page?: number; size?: number }) {
  const { data } = await http.get('/admin/feedback', { params })
  return data as { total: number; items: FeedbackRow[] }
}

export async function reviewFeedback(id: number, action: 'resolved' | 'dismissed', adminNote?: string) {
  const { data } = await http.patch(`/admin/feedback/${id}`, { action, admin_note: adminNote })
  return data
}

export async function recomputeWeights() {
  const { data } = await http.post('/admin/feedback/recompute')
  return data
}

export async function setChunkWeight(chunkId: number, weight: number) {
  const { data } = await http.post(`/admin/chunks/${chunkId}/weight`, { weight })
  return data
}

export async function addManualDocument(payload: { question: string; answer: string; heading?: string }) {
  const { data } = await http.post('/admin/documents', payload)
  return data
}

export async function mergeEntities(sourceId: number, targetId: number) {
  const { data } = await http.post('/admin/graph/merge', { source_id: sourceId, target_id: targetId })
  return data
}

export async function listAdminConversations(params: PageParams): Promise<Page<AdminConversation>> {
  return (await http.get('/admin/conversations', { params })).data
}

export async function getAdminConversation(id: number): Promise<AdminConversation & { messages: AdminMessage[] }> {
  return (await http.get(`/admin/conversations/${id}`)).data
}

export async function getSettings(): Promise<AdminSettings> {
  return (await http.get('/admin/settings')).data
}

export async function saveSettings(params: Partial<RetrievalSettings>) {
  await http.patch('/admin/settings', params)
}

export async function testSettings(): Promise<{ latency_ms: number; llm_mock: boolean }> {
  return (await http.post('/admin/settings/test', {}, { timeout: 90000 })).data
}

export async function health(): Promise<{ status: string; version: string; vectors: number }> {
  return (await http.get('/health')).data
}
