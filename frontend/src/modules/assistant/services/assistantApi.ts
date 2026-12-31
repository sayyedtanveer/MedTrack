import { isAxiosError } from "axios"
import { apiClient } from "@/services/api-client"
import type {
  AssistantAdmin,
  AssistantResponse,
  CommandContext,
  KnowledgeEntry,
  KnowledgeKind,
  ModelVersion,
  VoiceLanguage,
} from "../types/assistantTypes"

const base = "/assistant"

export const assistantApi = {
  async voiceLanguages(signal: AbortSignal): Promise<VoiceLanguage[]> {
    const { data } = await apiClient.get<{ languages: VoiceLanguage[] }>(`${base}/voice`, {
      signal, timeout: 5000,
    })
    return data.languages
  },

  async transcribe(audio: Blob, language: VoiceLanguage, signal: AbortSignal): Promise<string> {
    try {
      const { data } = await apiClient.post<{ transcript: string }>(`${base}/voice/transcribe`, audio, {
        params: { language }, headers: { "Content-Type": audio.type }, signal, timeout: 15000,
      })
      return data.transcript
    } catch (error) {
      if (isAxiosError(error) && error.response?.status === 429) {
        throw new Error("Too many voice recordings in a short time. Wait a minute or type your command.")
      }
      throw error
    }
  },

  async command(text: string, context: CommandContext): Promise<AssistantResponse> {
    const response = await apiClient.post<AssistantResponse>(`${base}/commands`, { text, ...context })
    return response.data
  },

  async confirm(id: string, actionId: string, remember: boolean): Promise<AssistantResponse> {
    const response = await apiClient.post<AssistantResponse>(`${base}/clarifications/${id}`, {
      action_id: actionId,
      remember,
    })
    return response.data
  },

  async administration(): Promise<AssistantAdmin> {
    const response = await apiClient.get<AssistantAdmin>(`${base}/admin`)
    return response.data
  },

  async saveKnowledge(kind: KnowledgeKind, entry: KnowledgeEntry): Promise<void> {
    await apiClient.put(`${base}/admin/knowledge`, { kind, ...entry })
  },

  async archiveKnowledge(kind: KnowledgeKind, phrase: string): Promise<void> {
    await apiClient.delete(`${base}/admin/knowledge`, { params: { kind, phrase } })
  },

  async review(id: string, actionId?: string): Promise<void> {
    await apiClient.post(`${base}/admin/unrecognized/${id}`, actionId ? { action_id: actionId } : { dismiss: true })
  },

  async train(): Promise<ModelVersion> {
    const response = await apiClient.post<ModelVersion>(`${base}/admin/models`)
    return response.data
  },
}
