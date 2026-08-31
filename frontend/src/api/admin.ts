/** 文档 / 图谱 / 统计 / 管理 API */
import { http } from './http'
import type { ChunkRow, DocumentRow, FeedbackRow, GapRow, GraphEdge, GraphNode, StatsOverview } from '../types'

// ---------- 文档 ----------
export async function listDocuments(): Promise<DocumentRow[]> {
  const { data } = await http.get('/documents')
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

export async function getJob(id: number) {
  const { data } = await http.get(`/jobs/${id}`)
  return data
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

export async function getEntity(id: number) {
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
