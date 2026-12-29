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
}
