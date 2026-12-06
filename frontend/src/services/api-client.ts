import axios, { AxiosError } from "axios"
import { useAuthStore } from "@/app/store/authStore"

// Default to `/api/v1` when `VITE_PROD_BACKEND_URL` is not provided in development.
// This keeps calls like `/inventory/...` routed to the backend via the dev proxy.
const DEFAULT_API_BASE = import.meta.env.VITE_PROD_BACKEND_URL ?? import.meta.env.VITE_API_URL ?? "/api/v1"

export const apiClient = axios.create({
  baseURL: DEFAULT_API_BASE,
  headers: {
    "Content-Type": "application/json",
  },
})

export default apiClient

function normalizeRequestUrl(url: string | undefined): string {
  if (!url) return ""
  try {
    const parsed = new URL(url, window.location.origin)
    return parsed.pathname.replace(/^\/api\/v1/, "")
  } catch {
    return url.replace(/^\/api\/v1/, "")
  }
}



export function isSessionInvalidError(error: unknown): boolean {
  if (!axios.isAxiosError(error) || error.response?.status !== 401) {
    return false
  }

  // Treat ANY 401 Unauthorized response as a session invalidation,
  // prompting a clean logout and redirect to the login screen.
  // The response interceptor already excludes login/register endpoints from this.
  return true
}

function isAuthRequest(url: string | undefined): boolean {
  const requestPath = normalizeRequestUrl(url)
  return requestPath.startsWith("/auth/login") || requestPath.startsWith("/auth/register")
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

function validationMessage(errors: unknown[]): string {
  return errors.map((error) => {
    if (!isRecord(error)) return "Validation error"
    if (typeof error.msg === "string") return error.msg
    if (typeof error.detail === "string") return error.detail
    return "Validation error"
  }).join(", ") || "Validation error"
}

/** Extract the message from an API or network error. */
export function extractErrorMessage(error: unknown, fallback = "An error occurred"): string {
  if (!axios.isAxiosError<unknown>(error)) {
    return error instanceof Error ? error.message || fallback : fallback
  }
  if (!error.response) {
    if (error.code === "ERR_NETWORK" || error.message === "Network Error") {
      return "Cannot reach the server. Please make sure the backend is running on port 8001."
    }
    return error.message || "Network error. Please check your connection."
  }

  const { data, status, statusText } = error.response
  if (typeof data === "string" && data) return data
  if (isRecord(data)) {
    if (isRecord(data.error) && typeof data.error.message === "string") {
      return data.error.message
    }
    if (typeof data.detail === "string") return data.detail
    if (status === 422 && Array.isArray(data.detail)) return validationMessage(data.detail)
    if (isRecord(data.detail) && typeof data.detail.message === "string") return data.detail.message
    if (typeof data.message === "string") return data.message
  }
  if (status === 422 && Array.isArray(data)) return validationMessage(data)
  return status === 422 ? "Validation error" : statusText || fallback
}

// Request interceptor: attach token, clear Content-Type for FormData, and clean up params
apiClient.interceptors.request.use(
  (config) => {
    const { token, tenant_id } = useAuthStore.getState()

    const headers = axios.AxiosHeaders.from(config.headers)

    // Add tenant ID header for multi-tenant support
    if (tenant_id) {
      headers.set("X-Tenant-ID", tenant_id)
    }

    if (token) {
      headers.set("Authorization", `Bearer ${token}`)
    }

    // When sending FormData, remove the default Content-Type so the browser
    // sets multipart/form-data with the correct boundary automatically.
    // If Content-Type is left as "application/json" Axios will not override
    // it and the backend multipart parser will reject the body.
    if (config.data instanceof FormData) {
      headers.delete("Content-Type")
    }

    config.headers = headers

    // Remove empty/null query parameters to prevent backend validation errors
    if (config.params) {
      Object.keys(config.params).forEach((key) => {
        const value = (config.params as Record<string, unknown>)[key]
        if (value === null || value === undefined || value === "") {
          delete (config.params as Record<string, unknown>)[key]
        }
      })
    }

    return config
  },
  (error) => Promise.reject(error)
)

// Response interceptor: handle errors and authentication
apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    // Handle true session invalidation. Page-specific 401s should surface to
    // the screen instead of clearing the whole ERP session during navigation.
    if (isSessionInvalidError(error) && !isAuthRequest(error.config?.url)) {
      const { logout } = useAuthStore.getState()
      logout()
      const loginPath = window.location.pathname.startsWith("/client") ? "/client/login" : "/login"
      if (window.location.pathname !== loginPath) {
        window.location.href = loginPath
      }
      return Promise.reject(error)
    }

    error.message = extractErrorMessage(error)
    return Promise.reject(error)
  }
)
