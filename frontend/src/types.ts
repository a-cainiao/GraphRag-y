/** 与后端 API 对应的类型定义 */

export interface Reference {
  no: number
  chunk_id: number
  document_id: number
  document_title: string
  heading_path: string
  content: string
  rrf: number
  cosine: number | null
  via_graph: boolean
}

export interface MatchedEntity {
  id: number
  name: string
  entity_type: string
}

export interface ChatMessage {
  id: number | null // 流式期间为空
  role: 'user' | 'assistant'
  content: string
  references?: Reference[]
  lowConfidence?: boolean
  matchedEntities?: MatchedEntity[]
  rewrittenQuery?: string
  streaming?: boolean
  feedbackRating?: number | null // 1 | -1 | null
}

export interface Conversation {
  id: number
  title: string
  created_at: string
}

export interface DocJob {
  id: number
  status: string
  step: string
  steps_log: { step: string; status: string; detail: string; ts: string }[]
  failed_chunks: any[] | null
  error: string | null
}

export interface DocumentRow {
  id: number
  filename: string
  title: string
  source_type: string
  char_count: number
  chunk_count: number | null
  status: string
  created_at: string
  latest_job: DocJob | null
}

export interface ChunkRow {
  id: number
  chunk_index: number
  chunk_type: string
  heading_path: string
  content: string
  char_count: number
  pos_count: number
  neg_count: number
  weight: number
  embedded: boolean
}

export interface GraphNode {
  id: number
  name: string
  entity_type: string
  description?: string
  aliases?: string[]
  mention_count?: number
}

export interface GraphEdge {
  source: number
  target: number
  relation_type: string
  description: string
  evidence_count: number
}

export interface FeedbackRow {
  id: number
  message_id: number
  rating: number
  reason: string | null
  comment: string | null
  status: string
  admin_note: string | null
  chunk_ids: number[]
  question: string
  answer: string
  hit_chunks: { chunk_id: number; rrf: number; cosine: number | null }[]
  created_at: string
}

export interface GapRow {
  type: 'low_confidence' | 'negative'
  message_id: number
  conversation_id: number
  question: string
  answer: string
  reason: string | null
  rating: number | null
  comment?: string | null
  created_at: string
}

export interface StatsOverview {
  documents: number
  chunks: number
  entities: number
  relations: number
  conversations: number
  messages: number
  feedback: { up: number; down: number; pending: number }
  top_entities: { id: number; name: string; entity_type: string; mention_count: number }[]
  top_cited_chunks: {
    chunk_id: number
    heading_path: string
    document_title: string
    weight: number
    pos_count: number
    neg_count: number
    cited_count: number
  }[]
}
