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

export type MessageStatus = 'complete' | 'streaming' | 'cancelled' | 'failed'

export interface ChatMessage {
  id: number | null
  role: 'user' | 'assistant'
  content: string
  status: MessageStatus
  error?: string
  references?: Reference[]
  lowConfidence?: boolean
  matchedEntities?: MatchedEntity[]
  rewrittenQuery?: string
  feedbackRating?: number | null // 1 | -1 | null
}

export interface Conversation {
  id: number
  title: string
  created_at: string
}

export interface ConversationDetail extends Conversation {
  messages: {
    id: number
    role: ChatMessage['role']
    content: string
    status: MessageStatus
    low_confidence: boolean
    references: Reference[]
    feedback_rating: number | null
  }[]
}

export interface DocJob {
  id: number
  document_id: number
  document_title: string
  document_filename: string
  started_at: string | null
  finished_at: string | null
  created_at: string
  status: string
  step: string
  steps_log: { step: string; status: string; detail: string; ts: string }[]
  failed_chunks: { chunk_index: number; heading_path: string; error: string }[] | null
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

export interface Evidence {
  chunk_id: number
  document_id: number
  document_title: string
  heading_path: string
  content: string
}

export interface EntityDetail extends GraphNode {
  weight: number
  neighbors: {
    direction: 'in' | 'out'
    relation_id: number
    other_id: number
    other_name: string
    relation_type: string
    evidence_count: number
    evidence: Evidence[]
  }[]
  chunks: Evidence[]
}

export interface FeedbackRow {
  id: number
  conversation_id: number
  reviewed_at: string | null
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
  trend: { date: string; questions: number; answered: number }[]
  hit_rate: number | null
  satisfaction: number | null
  failed_jobs: number
  pending_jobs: number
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

export interface AdminConversation {
  id: number
  title: string
  created_at: string
  message_count: number
}

export interface AdminMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  created_at: string
  model: string | null
  latency_ms: number | null
  status: string
  feedback_rating: number | null
  low_confidence: boolean
  references: Reference[]
  retrieval_context: {
    chunks?: (Reference & { bm25?: number; score?: number })[]
    rewritten_query?: string
    query_entities?: MatchedEntity[]
    entities?: MatchedEntity[]
    relations?: { source_name: string; type: string; target_name: string }[]
    timings_ms?: Record<string, number>
  } | null
}

export interface RetrievalSettings {
  llm_chat_model: string
  llm_extract_model: string
  enable_query_rewrite: boolean
  enable_bm25: boolean
  enable_rerank: boolean
  low_confidence_threshold: number
  retrieval_vector_top_k: number
  context_max_chunks: number
  graph_hops: number
}

export interface AdminSettings extends RetrievalSettings {
  llm_mock: boolean
  llm_base_url: string
  llm_embedding_model: string
  llm_embedding_dim: number
}
