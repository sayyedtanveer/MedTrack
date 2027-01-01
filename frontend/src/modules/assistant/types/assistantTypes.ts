export interface AssistantAction {
  id: string
  label: string
  kind: "search" | "navigate" | "guide" | "report"
}

export type VoiceLanguage = "en-IN" | "hi-IN"

export interface CommandContext {
  previous_action?: string
  previous_query?: string
  awaiting_query?: boolean
  current_work_order_id?: string
  catalog_context?: boolean
  previous_bom_version?: string
  structured_context?: Record<string, unknown>
}

export interface AssistantResponse {
  kind: "action" | "answer" | "clarify" | "unrecognized" | "unavailable" | "expired"
  action: AssistantAction | null
  query: string
  bom_version?: string | null
  answer: string | null
  clarification_id: string | null
  choices: AssistantAction[]
  search_scopes: string[]
  model_version: string | null
  learned: boolean
  learning_available: boolean
  results?: SearchResult[]
  navigation_href?: string | null
  total_count?: number | null
  query_spec?: Record<string, unknown> | null
  structured_context?: Record<string, unknown> | null
  diagnostics?: Record<string, unknown> | null
  suggested_followups?: string[]
}

export interface SearchResult {
  id: string
  label: string
  detail: string
  href: string
}

export type KnowledgeKind = "pattern" | "synonym" | "article"

export interface KnowledgeEntry {
  phrase: string
  value: string
}

export interface ModelVersion {
  version: string
  algorithm: string
  sample_count: number
}

export interface AssistantAdmin {
  actions: AssistantAction[]
  patterns: KnowledgeEntry[]
  synonyms: KnowledgeEntry[]
  articles: KnowledgeEntry[]
  unrecognized: {
    id: string
    phrase: string
    status: string
    choices: string[]
    action_id: string | null
    created_at: string
  }[]
  models: ModelVersion[]
  diagnostics_summary?: {
    total_queries: number
    recognized_rate: number
    p50_ms: number
    p95_ms: number
    avg_ms: number
    by_status: Record<string, number>
    by_entity: Record<string, number>
  } | null
  recent_diagnostics?: {
    timestamp: string
    question: string
    normalized_text: string
    entity: string | null
    operation: string | null
    metric: string | null
    confidence: number
    adapter: string
    duration_ms: number
    result_status: string
    error_class?: string | null
  }[]
}
