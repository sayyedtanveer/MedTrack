import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import axios from "axios"
import { ReactNode, useEffect, useState } from "react"
import { useAuthStore } from "@/app/store/authStore"

export function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  if (failureCount >= 1 || !axios.isAxiosError(error) || axios.isCancel(error)) return false
  const status = error.response?.status
  // Retry a transient network/server failure once, not invalid inputs,
  // expired sessions, permission denials or rate-limit responses.
  return status === undefined || status >= 500
}

export function QueryProvider({ children }: { children: ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 5 * 60 * 1000, // 5 minutes
            retry: shouldRetryQuery,
            refetchOnWindowFocus: false, // Prevent unnecessary fetches
            // Handle errors gracefully
            throwOnError: false, // Don't throw errors, let components handle them
            gcTime: 10 * 60 * 1000, // Garbage collect after 10 minutes
          },
          mutations: {
            retry: false, // Writes are not necessarily idempotent (orders, payments, stock).
            throwOnError: false, // Handle mutation errors in components
          },
        },
      })
  )

  // Query keys are mostly tenant-agnostic. Never reuse a previous session's
  // ERP data after logout or a workspace switch, even while it is still fresh.
  useEffect(() => useAuthStore.subscribe((state, previous) => {
    if (state.token !== previous.token || state.tenant_id !== previous.tenant_id) {
      queryClient.getQueryCache().clear()
    }
  }), [queryClient])

  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
}
