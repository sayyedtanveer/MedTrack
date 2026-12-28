import React from "react"
import { act, renderHook } from "@testing-library/react"
import { useQueryClient } from "@tanstack/react-query"
import { afterEach, describe, expect, it, vi } from "vitest"
import { QueryProvider, shouldRetryQuery } from "@/app/providers/QueryProvider"
import { useAuthStore } from "@/app/store/authStore"
import { authService } from "@/services/auth.service"
import { apiClient } from "@/services/api-client"
import type { MeResponse } from "@/types/auth.types"

vi.stubGlobal("React", React)

afterEach(() => {
  useAuthStore.getState().logout()
  vi.restoreAllMocks()
})

function axiosError(status?: number) {
  return { isAxiosError: true, response: status === undefined ? undefined : { status } }
}

describe("shared request performance", () => {
  it("does not retry auth, permission, validation, rate limit or canceled queries", () => {
    for (const status of [400, 401, 403, 404, 409, 422, 429]) {
      expect(shouldRetryQuery(0, axiosError(status))).toBe(false)
    }
    expect(shouldRetryQuery(0, axiosError(503))).toBe(true)
    expect(shouldRetryQuery(0, axiosError())).toBe(true)
    expect(shouldRetryQuery(1, axiosError(503))).toBe(false)
    expect(shouldRetryQuery(0, { isAxiosError: true, __CANCEL__: true })).toBe(false)
    expect(shouldRetryQuery(0, new TypeError("bug"))).toBe(false)
  })

  it("does not retry non-idempotent mutations and clears old session cache", () => {
    useAuthStore.getState().setAuth("test-token-a", "tenant-a")
    const { result } = renderHook(() => useQueryClient(), { wrapper: QueryProvider })
    const client = result.current
    expect(client.getDefaultOptions().mutations?.retry).toBe(false)
    client.setQueryData(["inventory"], { owner: "tenant-a" })
    act(() => useAuthStore.getState().setAuth("test-token-b", "tenant-b"))
    expect(client.getQueryData(["inventory"])).toBeUndefined()
    client.setQueryData(["inventory"], { owner: "tenant-b" })
    act(() => useAuthStore.getState().logout())
    expect(client.getQueryData(["inventory"])).toBeUndefined()
  })

  it("deduplicates simultaneous profile requests only within the same token", async () => {
    const data = { user: { id: "test-user" }, tenant: { id: "tenant-a" }, permissions: [] } as MeResponse
    const request = vi.spyOn(apiClient, "get").mockResolvedValue({ data })
    useAuthStore.getState().setAuth("test-token-a", "tenant-a")
    const first = authService.getMe()
    const duplicate = authService.getMe()
    expect(first).toBe(duplicate)
    expect(request).toHaveBeenCalledTimes(1)
    useAuthStore.getState().setAuth("test-token-b", "tenant-b")
    const other = authService.getMe()
    expect(other).not.toBe(first)
    expect(request).toHaveBeenCalledTimes(2)
    await Promise.all([first, duplicate, other])
    await authService.getMe()
    expect(request).toHaveBeenCalledTimes(3)
  })
})
