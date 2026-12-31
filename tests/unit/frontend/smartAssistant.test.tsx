import React from "react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { SmartAssistant } from "@/modules/assistant/components/SmartAssistant"
import AssistantManagementPage from "@/modules/assistant/pages/AssistantManagementPage"
import { assistantApi } from "@/modules/assistant/services/assistantApi"
import { searchErp } from "@/modules/assistant/services/erpActions"
import * as voiceCapture from "@/modules/assistant/services/voiceCapture"
import type { AssistantResponse } from "@/modules/assistant/types/assistantTypes"
import { apiClient } from "@/services/api-client"

vi.mock("@/hooks/usePermissions", () => ({
  usePermissions: () => ({ hasPermission: () => true }),
}))

const action = { id: "create_purchase", label: "Create purchase order", kind: "guide" } as const
const reply: AssistantResponse = {
  kind: "clarify",
  action: null,
  query: "",
  answer: null,
  clarification_id: "ticket",
  choices: [action],
  search_scopes: [],
  model_version: null,
  learned: false,
  learning_available: true,
}

describe("SmartAssistant", () => {
  beforeEach(() => {
    vi.spyOn(assistantApi, "voiceLanguages").mockResolvedValue([])
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it("links product search results to inventory when Product Master is unavailable", async () => {
    const get = vi.spyOn(apiClient, "get").mockResolvedValueOnce({
      data: { items: [{ id: "finished-id", code: "FG-24", name: "Brass valve", available_stock: 14 }] },
    })

    const { results } = await searchErp(["products"], "Brass", false)

    expect(get).toHaveBeenCalledWith("/inventory/materials", {
      params: { page: 1, page_size: 6, material_type: "finished", query: "Brass" },
    })
    expect(results).toEqual([{
      id: "material:finished-id",
      href: "/inventory/products?productId=finished-id",
      label: "FG-24 · Brass valve",
      detail: "Available stock: 14",
    }])
  })

  it("confirms an unfamiliar command and hands off to the real purchase order form", async () => {
    const command = vi.spyOn(assistantApi, "command").mockResolvedValue(reply)
    const confirm = vi.spyOn(assistantApi, "confirm").mockResolvedValue({
      ...reply,
      kind: "action",
      action,
      choices: [],
      learned: true,
    })
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)

    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    fireEvent.change(screen.getByRole("textbox", { name: "Assistant command" }), {
      target: { value: "prepare amber paperwork" },
    })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))
    expect(await screen.findByText("Which action did you mean?")).toBeInTheDocument()
    expect(command).toHaveBeenCalledWith("prepare amber paperwork", {})
    expect(screen.getByLabelText("Remember this phrase for me")).toBeChecked()

    fireEvent.click(screen.getByRole("button", { name: "Create purchase order" }))
    expect(await screen.findByText("Saved to your command patterns. Create purchase order")).toBeInTheDocument()
    expect(confirm).toHaveBeenCalledWith("ticket", "create_purchase", true)
    expect(screen.getByRole("link", { name: "Continue to the ERP form" })).toHaveAttribute(
      "href", "/procurement/purchase-orders?create=1",
    )
  })

  it("sends the full Hinglish prompt to the server and shows calculated report metrics", async () => {
    const command = vi.spyOn(assistantApi, "command").mockResolvedValue({
      ...reply, kind: "action", choices: [],
      action: { id: "production_summary", label: "Production summary", kind: "report" },
    })
    const get = vi.spyOn(apiClient, "get").mockResolvedValue({
      data: { by_status: [{ status: "COMPLETED", count: 7 }], cycle_time_hours: 14 },
    })
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)
    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    fireEvent.change(screen.getByRole("textbox", { name: "Assistant command" }), {
      target: { value: "mujhe production report dikhao" },
    })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))
    const report = await screen.findByRole("article", { name: "Assistant reply" })
    expect(report).toHaveTextContent(/Work orders:\s*7/)
    expect(report).toHaveTextContent(/Average cycle time:\s*14/)
    expect(command).toHaveBeenCalledWith("mujhe production report dikhao", {})
    expect(get).toHaveBeenCalledWith("/reports/production/summary")
    expect(screen.getByRole("link", { name: "Open in MedTrack" })).toHaveAttribute(
      "href", "/reports?module=production&report=production-summary",
    )
  })

  it("shows low-stock names and counts in chat and requests the next page there", async () => {
    const stock = { id: "inventory_low_stock", label: "Show low-stock items", kind: "report" } as const
    const command = vi.spyOn(assistantApi, "command").mockResolvedValueOnce({
      ...reply, kind: "answer", choices: [], action: stock, query: "0",
      answer: "Low-stock items: 12\n• Brass Rod (MAT-204) — Available 5 EA · Reorder level 8 EA",
    }).mockResolvedValueOnce({
      ...reply, kind: "answer", choices: [], action: stock, query: "end",
      answer: "Low-stock items: 12\n• Steel Bolt (MAT-206) — Available 1 EA · Reorder level 5 EA",
    })
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)
    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    fireEvent.change(screen.getByRole("textbox", { name: "Assistant command" }), {
      target: { value: "low stock names and count" },
    })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))
    const first = await screen.findByRole("article", { name: "Assistant reply" })
    expect(first).toHaveTextContent(/Low-stock items:\s*12/)
    expect(first).toHaveTextContent("Brass Rod (MAT-204)")
    fireEvent.click(screen.getByRole("button", { name: "Show more low-stock items" }))
    expect(await screen.findByText(/Steel Bolt/)).toBeInTheDocument()
    expect(command).toHaveBeenLastCalledWith("show more", {
      previous_action: "inventory_low_stock", previous_query: "0",
    })
  })

  it("shows actual progress and the next step for the open work order", async () => {
    const orderId = "abe40c2a-e6c4-4b03-918d-4a3edd72cb81"
    const path = `/work-orders/${orderId}`
    const phrase = "show my ye wala work order progress"
    const command = vi.spyOn(assistantApi, "command").mockResolvedValue({
      ...reply,
      kind: "action",
      action: { id: "work_progress", label: "Show work order progress", kind: "report" },
      choices: [],
    })
    const get = vi.spyOn(apiClient, "get").mockResolvedValueOnce({
      data: { id: orderId, wo_number: "WO-204", status: "PLANNED", produced_quantity: 0 },
    }).mockResolvedValueOnce({
      data: {
        wo_number: "WO-204", status: "PLANNED", planned_quantity: 12,
        produced_quantity: 0, percent_complete: 0, remaining_quantity: 12, operations: [],
      },
    })
    const post = vi.spyOn(apiClient, "post")
    render(<MemoryRouter initialEntries={[path]}><SmartAssistant /></MemoryRouter>)

    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    fireEvent.change(screen.getByRole("textbox", { name: "Assistant command" }), { target: { value: phrase } })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))

    expect(await screen.findByText(/Produced 0 of 12 planned/)).toBeInTheDocument()
    expect(screen.getByRole("article", { name: "Assistant reply" })).toHaveTextContent(/Release Work Order WO-204/)
    expect(command).toHaveBeenCalledWith(phrase, { current_work_order_id: orderId })
    expect(get).toHaveBeenCalledWith(`${path}/progress`)
    expect(screen.getByRole("link", { name: /Open WO-204/ })).toHaveAttribute("href", path)
    expect(post).not.toHaveBeenCalled()
  })

  it("reports a command error and preserves the draft for retry", async () => {
    vi.spyOn(assistantApi, "command").mockRejectedValueOnce(new Error("Assistant is temporarily unavailable"))
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)
    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    const input = screen.getByRole("textbox", { name: "Assistant command" })
    fireEvent.change(input, { target: { value: "search bolts" } })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))

    expect(await screen.findByRole("alert")).toHaveTextContent("Assistant is temporarily unavailable")
    expect(input).toHaveValue("search bolts")
    expect(screen.getByRole("button", { name: "Send command" })).toBeEnabled()
  })

  it("looks up a variant BOM by code and displays ERP components and standard cost", async () => {
    const variant = { id: "variant-id", code: "VALVE-24", name: "Brass valve" }
    const bom = { id: "bom-id", version: "2", is_active: true, variant_id: variant.id }
    const phrase = "BOM costing for VALVE-24"
    vi.spyOn(assistantApi, "command").mockResolvedValue({
      ...reply,
      kind: "action",
      action: { id: "bom_details", label: "Show BOM details", kind: "report" },
      choices: [],
      query: variant.code,
    })
    const get = vi.spyOn(apiClient, "get").mockImplementation(async (path: string) => {
      const responses: Record<string, unknown> = {
        "/products/templates": { items: [] },
        "/products/variants": { items: [variant] },
        "/products/variant-id/boms": { items: [{ ...bom, version: "1", is_active: false }, bom], total: 2, page_size: 50 },
        "/boms/bom-id/tree": { name: "Brass valve", children: [
          { code: "MAT-104", name: "Brass rod", quantity: 2, unit: "EA", unit_cost: 8, cost: 16 },
        ] },
        "/boms/bom-id/cost": {
          is_complete: true, currency_code: "INR", material_cost: 16, operation_cost: 2, making_cost: 1, total_cost: 19,
        },
      }
      return { data: responses[path] }
    })
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)
    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    fireEvent.change(screen.getByRole("textbox", { name: "Assistant command" }), { target: { value: phrase } })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))

    const answer = await screen.findByRole("article", { name: "Assistant reply" })
    expect(answer).toHaveTextContent("BOM 2 · Active")
    expect(answer).toHaveTextContent("19.00 INR")
    expect(answer).toHaveTextContent("MAT-104 · Brass rod · 2 EA · 8.00 INR/EA · 16.00 INR contribution")
    expect(get).toHaveBeenCalledWith("/products/variant-id/boms", { params: { is_template: false, page: 1, page_size: 50 } })
    expect(screen.getByRole("link", { name: /Open BOM 2/ })).toHaveAttribute("href", "/bom/bom-id")
  })

  it("uses the open BOM and explains missing costs without displaying a zero total", async () => {
    const bomId = "fcda887f-1c48-4381-b725-6d647623ead6"
    const phrase = "kaunsa materail ye bom me use hua"
    const command = vi.spyOn(assistantApi, "command").mockResolvedValue({
      ...reply, kind: "action", choices: [],
      action: { id: "bom_details", label: "Show BOM details", kind: "report" },
    })
    const get = vi.spyOn(apiClient, "get")
      .mockResolvedValueOnce({ data: { id: bomId, version: "1", is_active: true, variant_id: "variant-id" } })
      .mockResolvedValueOnce({ data: { name: "Brass valve", children: [{ name: "Brass rod", quantity: 2 }] } })
      .mockResolvedValueOnce({ data: { is_complete: false, total_cost: 0, missing_costs: [
        { code: "MAT-104", message: "Approved standard cost is missing" },
      ] } })
      .mockResolvedValueOnce({ data: { id: "variant-id", code: "VALVE-24", name: "Brass valve" } })
    render(<MemoryRouter initialEntries={[`/bom/${bomId}`]}><SmartAssistant /></MemoryRouter>)
    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    fireEvent.change(screen.getByRole("textbox", { name: "Assistant command" }), { target: { value: phrase } })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))

    const answer = await screen.findByRole("article", { name: "Assistant reply" })
    expect(answer).toHaveTextContent("Brass valve (VALVE-24) · BOM 1 · Active")
    expect(answer).toHaveTextContent("Approved standard cost is missing")
    expect(answer).toHaveTextContent("Brass rod · 2")
    expect(answer).not.toHaveTextContent("0.00")
    expect(command).toHaveBeenCalledWith(phrase, { catalog_context: true })
    expect(get).toHaveBeenCalledWith(`/boms/${bomId}/cost`, { params: { max_depth: 20 } })
  })

  it("passes a selected supplier into the purchase order form", async () => {
    vi.spyOn(assistantApi, "command").mockResolvedValue({
      ...reply, kind: "action", action, query: "Aurora", choices: [],
    })
    const suppliers = vi.spyOn(apiClient, "get").mockResolvedValue({
      data: { items: [{ id: "supplier-id", code: "SUP-1", name: "Aurora Metals" }] },
    })
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)

    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    fireEvent.change(screen.getByRole("textbox", { name: "Assistant command" }), {
      target: { value: "Aurora ke liye purchase order banao" },
    })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))

    expect(await screen.findByRole("link", { name: /Aurora Metals/ })).toHaveAttribute(
      "href", "/procurement/purchase-orders?create=1&supplierId=supplier-id&supplierCode=SUP-1",
    )
    expect(suppliers).toHaveBeenCalledWith("/suppliers", {
      params: { search: "Aurora", is_active: true, limit: 6 },
    })
  })

  it("sends replies to speech synthesis after the user opts in", async () => {
    class BrowserUtterance {
      onstart?: () => void
      onend?: () => void
      constructor(public text: string) {}
    }
    const speak = vi.fn((utterance: BrowserUtterance) => {
      utterance.onstart?.()
      utterance.onend?.()
    })
    vi.stubGlobal("SpeechSynthesisUtterance", BrowserUtterance)
    vi.stubGlobal("speechSynthesis", { speak, cancel: vi.fn() })
    vi.spyOn(assistantApi, "command").mockResolvedValue({ ...reply, kind: "answer", answer: "सामग्री सूची" })
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)

    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    fireEvent.click(screen.getByRole("checkbox", { name: "Read replies aloud" }))
    fireEvent.change(screen.getByRole("textbox", { name: "Assistant command" }), {
      target: { value: "Help with materials" },
    })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))

    expect(await screen.findByText("सामग्री सूची")).toBeInTheDocument()
    expect(speak).toHaveBeenCalledWith(expect.objectContaining({ text: "सामग्री सूची", lang: "hi-IN" }))
    expect(screen.getByText("Finished reading reply.")).toBeInTheDocument()
  })

  it("plays a long reply in short sections when Play reply is tapped", async () => {
    const text = "The standard cost is sixteen rupees per unit. ".repeat(12).trim()
    class BrowserUtterance {
      onstart?: () => void
      onend?: () => void
      constructor(public text: string) {}
    }
    const speak = vi.fn((utterance: BrowserUtterance) => {
      utterance.onstart?.()
      utterance.onend?.()
    })
    vi.stubGlobal("SpeechSynthesisUtterance", BrowserUtterance)
    vi.stubGlobal("speechSynthesis", { speak, cancel: vi.fn() })
    vi.spyOn(assistantApi, "command").mockResolvedValue({ ...reply, kind: "answer", answer: text })
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)
    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    fireEvent.change(screen.getByRole("textbox", { name: "Assistant command" }), { target: { value: "BOM cost" } })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))

    const play = await screen.findByRole("button", { name: "Play reply" })
    expect(speak).not.toHaveBeenCalled()
    fireEvent.click(play)
    const sections = speak.mock.calls.map(([utterance]) => utterance.text)
    expect(sections.length).toBeGreaterThan(1)
    expect(sections.every(section => section.length <= 160)).toBe(true)
    expect(sections.join(" ")).toBe(text)
    expect(screen.getByText("Finished reading reply.")).toBeInTheDocument()
  })

  it("places browser speech recognition results in the editable command input", async () => {
    class BrowserRecognition extends EventTarget {
      onresult?: (result: { results: { transcript: string }[][] }) => void
      start(): void {
        this.onresult?.({ results: [[{ transcript: "stock dikhao" }]] })
      }
      abort(): void {}
    }
    vi.stubGlobal("SpeechRecognition", BrowserRecognition)
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)
    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    const microphone = screen.getByRole("button", { name: "Start voice input" })
    await waitFor(() => expect(microphone).toBeEnabled())
    fireEvent.click(microphone)

    expect(screen.getByRole("textbox", { name: "Assistant command" })).toHaveValue("stock dikhao")
  })

  it("shows the cause when the browser cannot reach its speech recognition service", async () => {
    class BrowserRecognition extends EventTarget {
      onerror?: (event: { error: string }) => void
      start(): void {
        this.onerror?.({ error: "network" })
      }
      abort(): void {}
    }
    vi.stubGlobal("SpeechRecognition", BrowserRecognition)
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)
    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    const microphone = screen.getByRole("button", { name: "Start voice input" })
    await waitFor(() => expect(microphone).toBeEnabled())
    fireEvent.click(microphone)

    expect(screen.getByRole("alert")).toHaveTextContent("The browser could not reach its speech recognition service.")
  })

  it("transcribes a microphone recording through MedTrack without browser speech recognition", async () => {
    vi.spyOn(assistantApi, "voiceLanguages").mockResolvedValue(["en-IN", "hi-IN"])
    vi.spyOn(voiceCapture, "supportsVoiceCapture").mockReturnValue(true)
    const audio = new Blob([new Uint8Array([0, 1, 2, 3])], { type: "audio/pcm" })
    vi.spyOn(voiceCapture, "startVoiceCapture").mockResolvedValue({
      finish: async () => audio,
    })
    const transcribe = vi.spyOn(assistantApi, "transcribe").mockResolvedValue("show sales orders")
    const command = vi.spyOn(assistantApi, "command").mockResolvedValue(reply)
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)
    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))

    fireEvent.click(await screen.findByRole("button", { name: "Start voice input" }))
    fireEvent.click(await screen.findByRole("button", { name: "Stop listening" }))
    const input = screen.getByRole("textbox", { name: "Assistant command" })
    await waitFor(() => expect(input).toHaveValue("show sales orders"))
    expect(transcribe).toHaveBeenCalledWith(audio, "en-IN", expect.any(AbortSignal))
    expect(command).not.toHaveBeenCalled()

    fireEvent.change(input, { target: { value: "show sales orders SO-123" } })
    fireEvent.click(screen.getByRole("button", { name: "Send command" }))
    await waitFor(() => expect(command).toHaveBeenCalledWith("show sales orders SO-123", {}))
  })

  it("rejects short or silent recordings and prepares a quiet signal for transcription", async () => {
    expect(() => voiceCapture.prepareVoiceRecording(new Float32Array(320), 16_000)).toThrow("too short")
    expect(() => voiceCapture.prepareVoiceRecording(new Float32Array(16_000), 16_000)).toThrow("almost no sound")
    const quiet = Float32Array.from({ length: 48_000 }, (_, index) => Math.sin(index / 20) * 0.01)
    const audio = voiceCapture.prepareVoiceRecording(quiet, 48_000)
    expect(audio.type).toBe("audio/pcm")
    expect(audio.size).toBe(32_000)
  })

  it("shows the selected microphone and explains an empty transcription", async () => {
    vi.spyOn(assistantApi, "voiceLanguages").mockResolvedValue(["en-IN"])
    vi.spyOn(voiceCapture, "supportsVoiceCapture").mockReturnValue(true)
    vi.spyOn(voiceCapture, "startVoiceCapture").mockResolvedValue({
      finish: async () => new Blob([new Uint8Array([1, 2])], { type: "audio/pcm" }),
      inputLabel: "Staging headset",
    })
    vi.spyOn(assistantApi, "transcribe").mockResolvedValue("")
    render(<MemoryRouter><SmartAssistant /></MemoryRouter>)
    fireEvent.click(screen.getByRole("button", { name: "Open MedTrack Assistant" }))
    fireEvent.click(await screen.findByRole("button", { name: "Start voice input" }))
    expect(await screen.findByText(/Input: Staging headset/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: "Stop listening" }))
    expect(await screen.findByRole("alert")).toHaveTextContent("captured sound but no words were recognized")
  })

  it("saves a synonym, approves an unfamiliar command, and displays the trained model", async () => {
    const model = { version: "model-2", algorithm: "multinomial-naive-bayes", sample_count: 120 }
    let models: typeof model[] = []
    vi.spyOn(assistantApi, "administration").mockImplementation(async () => ({
      actions: [action], patterns: [], synonyms: [], articles: [], models,
      unrecognized: [{
        id: "unfamiliar", phrase: "prepare amber paperwork", status: "pending",
        choices: [action.id], action_id: null, created_at: "2026-12-28T08:00:00Z",
      }],
    }))
    const save = vi.spyOn(assistantApi, "saveKnowledge").mockResolvedValue()
    const review = vi.spyOn(assistantApi, "review").mockResolvedValue()
    vi.spyOn(assistantApi, "train").mockImplementation(async () => {
      models = [model]
      return model
    })
    const queryClient = new QueryClient({ defaultOptions: { queries: { gcTime: 0 } } })
    render(<QueryClientProvider client={queryClient}><MemoryRouter><AssistantManagementPage /></MemoryRouter></QueryClientProvider>)

    fireEvent.change(await screen.findByLabelText("Entry type"), { target: { value: "synonym" } })
    fireEvent.change(screen.getByLabelText("Phrase"), { target: { value: "samaan" } })
    fireEvent.change(screen.getByLabelText("Canonical phrase"), { target: { value: "materials" } })
    fireEvent.click(screen.getByRole("button", { name: "Save entry" }))
    await waitFor(() => expect(save).toHaveBeenCalledWith("synonym", { phrase: "samaan", value: "materials" }))

    fireEvent.click(screen.getByRole("button", { name: "Unrecognized commands" }))
    fireEvent.change(screen.getByLabelText("Action for prepare amber paperwork"), { target: { value: action.id } })
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve for tenant" })).toBeEnabled())
    fireEvent.click(screen.getByRole("button", { name: "Approve for tenant" }))
    await waitFor(() => expect(review).toHaveBeenCalledWith("unfamiliar", action.id))

    fireEvent.click(screen.getByRole("button", { name: "Model versions" }))
    await waitFor(() => expect(screen.getByRole("button", { name: "Train new version" })).toBeEnabled())
    fireEvent.click(screen.getByRole("button", { name: "Train new version" }))
    expect(await screen.findByText("model-2 · Active")).toBeInTheDocument()
  })
})
