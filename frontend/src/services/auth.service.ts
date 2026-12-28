import { apiClient } from "./api-client"
import { AuthResponse, MeResponse } from "@/types/auth.types"
import { useAuthStore } from "@/app/store/authStore"

interface LoginRequest {
  email: string
  password: string
  workspace_slug?: string
  tenant_id?: string
}

interface RegisterTenantRequest {
  name: string
  slug: string
  plan: string
  admin_email: string
  admin_password: string
  admin_first_name: string
  admin_last_name: string
}

interface RegisterResponse {
  tenant_id: string
  admin_user_id: string
  access_token?: string | null
}

let pendingProfile: { token: string | null; promise: Promise<MeResponse> } | null = null

export const authService = {
  async login(data: LoginRequest): Promise<AuthResponse> {
    const response = await apiClient.post<AuthResponse>("/auth/login", data)
    return response.data
  },

  async registerTenant(data: RegisterTenantRequest): Promise<RegisterResponse> {
    const response = await apiClient.post<RegisterResponse>("/auth/register-tenant", data)
    return response.data
  },

  getMe(): Promise<MeResponse> {
    const token = useAuthStore.getState().token
    if (pendingProfile?.token === token) return pendingProfile.promise

    // Login and the root auth initializer can request the same profile at
    // the same time. Share only the in-flight request for this exact session.
    const promise = apiClient.get<MeResponse>("/auth/me").then((response) => response.data)
      .finally(() => {
        if (pendingProfile?.promise === promise) pendingProfile = null
      })
    pendingProfile = { token, promise }
    return promise
  },
}
