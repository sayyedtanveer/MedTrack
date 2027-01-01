import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react"
import { Bot, Mic, Send, Sparkles, Volume2, VolumeX, Zap, Trash2 } from "lucide-react"
import { Link, useLocation } from "react-router-dom"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { usePermissions } from "@/hooks/usePermissions"
import { normalizeRole } from "@/lib/roles.config"
import { extractErrorMessage } from "@/services/api-client"
import { useAssistantVoice } from "../hooks/useAssistantVoice"
import { assistantApi } from "../services/assistantApi"
import { bomDetails, bomPageContext } from "../services/bomDetails"
import { assistantDestinations, findGuideTargets, readAssistantQueue, readAssistantReport, searchErp } from "../services/erpActions"
import { workOrderGuidance, workOrderPageId } from "../services/workOrderGuidance"
import { workflowHelp } from "../services/workflowHelp"
import { SiriOrb } from "./SiriOrb"
import type { AssistantAction, AssistantResponse, CommandContext, SearchResult } from "../types/assistantTypes"


interface Message {
  id: number
  source: "user" | "assistant"
  text: string
  response?: AssistantResponse
  results?: SearchResult[]
  destination?: string
  checklist?: string[]
  details?: { label: string; lines: string[] }[]
  hasMore?: boolean
  suggestedFollowups?: string[]
}

function ReplyText({ text }: { text: string }): ReactNode {
  const blocks: (string | string[])[] = []
  for (const line of text.split("\n").map(part => part.trim()).filter(Boolean)) {
    if (line.startsWith("• ")) {
      const previous = blocks[blocks.length - 1]
      if (Array.isArray(previous)) previous.push(line.slice(2))
      else blocks.push([line.slice(2)])
    } else {
      blocks.push(line)
    }
  }

  return <div className="space-y-2 break-words leading-relaxed">
    {blocks.map((block, index) => {
      if (Array.isArray(block)) return (
        <ul key={index} className="list-disc space-y-1 pl-5">
          {block.map((item, row) => <li key={row}>{item}</li>)}
        </ul>
      )
      const field = /^([^:]{1,72}):\s+(.+)$/.exec(block)
      if (field) return <p key={index}><strong>{field[1]}:</strong> {field[2]}</p>
      return <p key={index} className={index === 0 && blocks.length > 1 ? "font-semibold" : undefined}>{block}</p>
    })}
  </div>
}

export function SmartAssistant(): ReactNode {
  const { hasPermission, role } = usePermissions()
  const pathname = useLocation().pathname
  const currentWorkOrder = workOrderPageId(pathname)
  const bomContext = bomPageContext(pathname, currentWorkOrder)
  const normalizedRole = normalizeRole(role)
  const canOpenProductMaster = normalizedRole === "ADMIN" || normalizedRole === "MANAGER"
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState("")
  const [messages, setMessages] = useState<Message[]>([])
  const [context, setContext] = useState<CommandContext>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [remember, setRemember] = useState(true)
  const mounted = useRef(false)
  const nextId = useRef(0)
  const inFlight = useRef(false)
  const thread = useRef<HTMLDivElement>(null)
  const latest = messages[messages.length - 1]
  const pending = latest?.response
  const voice = useAssistantVoice(setDraft, open)

  useEffect(() => {
    if (open && thread.current) thread.current.scrollTop = thread.current.scrollHeight
  }, [busy, messages, open])

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  function append(message: Omit<Message, "id">): void {
    if (!mounted.current) return
    const id = ++nextId.current
    setMessages(previous => [...previous.slice(-39), { ...message, id }])
    if (message.source === "assistant") voice.speak(message.text)
  }

  async function handleResponse(response: AssistantResponse, confirmed = false): Promise<void> {
    if (response.kind === "answer" && response.answer) {
      append({
        source: "assistant",
        text: response.answer,
        results: response.results?.length ? response.results : undefined,
        destination: response.navigation_href ?? undefined,
        hasMore: response.action?.id === "inventory_low_stock" && /^[0-9]+(?:\||$)/.test(response.query),
        suggestedFollowups: response.suggested_followups?.length ? response.suggested_followups : undefined,
      })
      if (response.structured_context) {
        setContext({ structured_context: response.structured_context })
      } else if (response.action?.kind === "report") {
        setContext({ previous_action: response.action.id, previous_query: response.query })
      }
      return
    }
    if (response.kind === "clarify" || response.kind === "unrecognized") {
      setRemember(true)
      append({
        source: "assistant",
        text: response.choices.length
          ? "Which action did you mean?"
          : "I couldn't identify a command. Try a phrase with a module name.",
        response,
      })
      return
    }
    if (response.kind !== "action" || !response.action) {
      append({
        source: "assistant",
        text: response.kind === "expired"
          ? "That clarification has expired. Submit the command again."
          : "This action is unavailable for your account.",
      })
      setContext({})
      return
    }

    const action = response.action
    if (action.id === "overdue_invoices") {
      const result = await readAssistantQueue(response.query)
      setContext({})
      append({ source: "assistant", ...result })
      return
    }
    const saved = response.learned
      ? confirmed ? "Saved to your command patterns. " : "Recognized a saved command. "
      : ""
    if (action.kind === "report" && (action.id.endsWith("_summary") || action.id.startsWith("report_"))) {
      const report = await readAssistantReport(action.id)
      setContext({})
      append({ source: "assistant", ...report, text: saved + report.text })
      return
    }
    if (action.id === "workflow_help") {
      const help = workflowHelp(response.query, response.search_scopes, canOpenProductMaster)
      setContext({})
      append({ source: "assistant", text: saved + help.text, results: help.results })
      return
    }
    if (action.id === "bom_details" || action.id === "bom_versions") {
      const bom = await bomDetails(response.query, bomContext, action.id === "bom_versions", response.bom_version)
      setContext({
        previous_action: action.id,
        previous_query: bom.reference ?? "",
        previous_bom_version: bom.awaitingQuery ? response.bom_version ?? undefined : undefined,
        awaiting_query: bom.awaitingQuery ?? false,
      })
      append({ source: "assistant", text: saved + bom.text, results: bom.results, details: bom.details })
      return
    }
    if (action.id === "work_progress") {
      const workOrder = await workOrderGuidance(response.query, currentWorkOrder)
      setContext({
        previous_action: "work_progress",
        previous_query: workOrder.workOrderId ?? response.query,
        awaiting_query: !workOrder.workOrderId && !response.query,
      })
      append({ source: "assistant", text: saved + workOrder.text, results: workOrder.results })
      return
    }
    const destination = action.id === "products" && !canOpenProductMaster
      ? { href: "/inventory/products" }
      : assistantDestinations[action.id]
    if (action.kind === "search") {
      const query = response.query.trim()
      setContext({ previous_action: action.id, previous_query: query, awaiting_query: action.id === "search" && !query })
      if (action.id === "search" && !query) {
        append({ source: "assistant", text: saved + "What record name or number should I search for?" })
        return
      }
      const { results, failures } = await searchErp(response.search_scopes, query, canOpenProductMaster)
      let text = results.length ? `Showing ${results.length} matching records.` : "No matching records found."
      if (failures && !results.length) text = "No matches were returned. Some sources could not be searched."
      if (failures && results.length) text += " Some sources could not be searched."
      append({ source: "assistant", text: saved + text, results, destination: destination?.href })
      return
    }

    setContext({})
    if (!destination) {
      append({ source: "assistant", text: "This action does not have an ERP destination." })
      return
    }
    let text = saved + action.label
    let results: SearchResult[] | undefined
    if (action.kind === "guide" && response.query.trim()) {
      try {
        results = await findGuideTargets(action.id, response.query.trim())
        text += results.length
          ? ". Choose a matching record to start the form."
          : ". No matching record was found. You can select one in the ERP form."
      } catch (cause) {
        text += `. ${extractErrorMessage(cause, "The record lookup failed. You can select one in the ERP form.")}`
      }
    }
    append({
      source: "assistant",
      text,
      results,
      destination: destination.href,
      checklist: destination.checklist,
    })
  }

  async function perform(work: () => Promise<void>): Promise<void> {
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setError("")
    try {
      await work()
    } catch (cause) {
      setError(extractErrorMessage(cause, "The assistant request failed."))
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    sendCommand(draft.trim())
  }

  function sendCommand(text: string): void {
    if (!text || inFlight.current) return
    
    append({ source: "user", text })
    void perform(async () => {
      const reply = await assistantApi.command(text, {
        ...context,
        ...(currentWorkOrder && { current_work_order_id: currentWorkOrder }),
        ...((bomContext.bomId || bomContext.productId) && { catalog_context: true }),
      })
      setDraft(current => current.trim() === text ? "" : current)
      await handleResponse(reply)
    })
  }

  function choose(action: AssistantAction): void {
    if (!pending) return
    void perform(async () => {
      if (pending.clarification_id) {
        await handleResponse(await assistantApi.confirm(pending.clarification_id, action.id, remember), true)
      } else {
        await handleResponse(await assistantApi.command(action.label, {}))
      }
    })
  }

  function changeOpen(next: boolean): void {
    setOpen(next)
    if (!next) voice.stopVoice()
  }

  function clearChat(): void {
    setMessages([])
    setContext({})
    voice.stopVoice()
  }

  return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogTrigger asChild>
        <Button
          className="group fixed bottom-20 left-3 z-40 gap-2 rounded-full bg-gradient-to-r from-blue-600 to-purple-600 shadow-lg transition-all hover:scale-110 hover:shadow-xl active:scale-95 md:bottom-6 md:left-auto md:right-6"
          aria-label="Open MedTrack Assistant"
        >
          <Sparkles className="h-5 w-5 animate-pulse" aria-hidden="true" />
          <span className="hidden text-white sm:inline">AI Assistant</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="flex max-h-[90dvh] w-[calc(100%-1rem)] max-w-xl flex-col gap-3 overflow-hidden rounded-xl border-2 border-blue-200 shadow-2xl sm:w-full dark:border-blue-800">
        <DialogHeader className="shrink-0 pr-6">
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-gradient-to-br from-blue-500 to-purple-600 shadow-md">
              <Bot className="h-7 w-7 text-white" />
            </div>
            <div>
              <DialogTitle className="bg-gradient-to-r from-blue-600 to-purple-600 bg-clip-text text-xl font-bold text-transparent">
                MedTrack AI Assistant
              </DialogTitle>
              <DialogDescription className="flex items-center gap-1 text-xs">
                <Zap className="h-3 w-3 text-yellow-500" />
                <span>Powered by intelligent voice & text</span>
              </DialogDescription>
            </div>
          </div>
        </DialogHeader>
        
        {/* Smart Control Panel */}
        <div className="shrink-0 rounded-lg border border-blue-200 bg-gradient-to-r from-blue-50 via-purple-50 to-pink-50 p-3 shadow-sm dark:border-blue-800 dark:from-blue-950/20 dark:via-purple-950/20 dark:to-pink-950/20">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
            {voice.canRecognize && (
              <div className="flex items-center gap-2">
                <Mic className="h-3.5 w-3.5 text-blue-600 dark:text-blue-400" />
                <select 
                  className="rounded-md border border-blue-300 bg-white px-3 py-1.5 text-xs font-medium text-gray-900 shadow-sm transition-all hover:border-blue-400 hover:shadow-md focus:outline-none focus:ring-2 focus:ring-blue-500 dark:border-blue-700 dark:bg-gray-800 dark:text-gray-100" 
                  value={voice.language}
                  onChange={event => voice.setLanguage(event.target.value === "hi-IN" ? "hi-IN" : "en-IN")}
                  disabled={voice.listening || voice.openingMicrophone || voice.voicePending}
                  aria-label="Voice language selection"
                >
                  <option value="en-IN">🇮🇳 English / Hinglish</option>
                  <option value="hi-IN">🇮🇳 हिंदी (Hindi)</option>
                </select>
              </div>
            )}
            {voice.microphones.length > 1 && (
              <select aria-label="Microphone input" value={voice.microphoneId}
                onChange={event => voice.setMicrophoneId(event.target.value)}
                disabled={voice.listening || voice.openingMicrophone || voice.voicePending}
                className="max-w-full rounded-md border bg-background px-2 py-1.5">
                <option value="">Default microphone</option>
                {voice.microphones.filter(device => device.deviceId !== "default").map((device, index) => (
                  <option key={device.deviceId} value={device.deviceId}>{device.label || `Microphone ${index + 1}`}</option>
                ))}
              </select>
            )}
            
            {voice.canSpeak && (
              <label className="flex cursor-pointer items-center gap-2 rounded-md border border-green-300 bg-white px-3 py-1.5 shadow-sm transition-all hover:border-green-400 hover:shadow-md dark:border-green-700 dark:bg-gray-800">
                {voice.readReplies ? (
                  <Volume2 className="h-3.5 w-3.5 text-green-600 dark:text-green-400" />
                ) : (
                  <VolumeX className="h-3.5 w-3.5 text-gray-400" />
                )}
                <input 
                  type="checkbox" 
                  checked={voice.readReplies} 
                  aria-label="Read replies aloud"
                  onChange={event => voice.changeReadReplies(event.target.checked)}
                  className="sr-only"
                />
                <span className="text-xs font-medium">Read replies aloud</span>
              </label>
            )}
            {voice.canSpeak && latest?.source === "assistant" && (
              <Button type="button" variant="outline" size="sm" disabled={voice.listening}
                onClick={() => voice.speak(latest.text, true)}>
                <Volume2 aria-hidden="true" /> Play latest reply
              </Button>
            )}
            
            {hasPermission("rbac:write") && (
              <Link 
                className="rounded-md bg-gradient-to-r from-blue-600 to-purple-600 px-3 py-1.5 text-xs font-medium text-white shadow-sm transition-all hover:shadow-md focus:outline-none focus:ring-2 focus:ring-blue-500" 
                to="/settings/assistant" 
                onClick={() => changeOpen(false)}
              >
                ⚙️ Settings
              </Link>
            )}
            
            {/* Clear Chat Button */}
            {messages.length > 0 && (
              <button
                onClick={clearChat}
                className="rounded-md border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-600 shadow-sm transition-all hover:bg-red-50 hover:shadow-md dark:border-red-700 dark:bg-gray-800 dark:text-red-400"
                title="Clear conversation"
              >
                <Trash2 className="inline h-3 w-3 mr-1" />
                Clear
              </button>
            )}
            
          </div>
        </div>

        {/* Conversation Thread with Enhanced UI */}
        <div ref={thread} className="min-h-28 flex-1 space-y-3 overflow-y-auto overscroll-contain pr-1 text-sm" role="log" aria-label="Conversation">
          {!messages.length && (
            <div className="space-y-6">
              {/* 3D Siri Orb */}
              {voice.canRecognize && <SiriOrb
                isListening={voice.listening}
                isOpening={voice.openingMicrophone}
                onTap={voice.toggleListening}
              />}
              
              {/* Welcome Message */}
              <div className="text-center">
                <p className="text-base font-semibold text-gray-700 dark:text-gray-300">
                  नमस्ते! How can I help you today?
                </p>
                <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
                  {voice.canRecognize ? "Tap the microphone to speak, or type your question." : "Type your question below."}
                </p>
              </div>
              
              {/* Quick Action Chips */}
              <div className="space-y-3 text-xs">
                <p className="text-center font-semibold text-gray-600 dark:text-gray-400">Try saying or tapping:</p>
                <div className="flex flex-wrap justify-center gap-2">
                  <button
                    onClick={() => setDraft("kitne BOMs hai system me?")}
                    className="group rounded-full bg-gradient-to-r from-blue-100 to-blue-200 px-4 py-2 text-xs font-medium text-blue-700 shadow-sm transition-all hover:scale-105 hover:shadow-md active:scale-95 dark:from-blue-900/30 dark:to-blue-800/30 dark:text-blue-300"
                  >
                    <span className="flex items-center gap-1">
                      📊 "How many BOMs?"
                    </span>
                  </button>
                  <button
                    onClick={() => setDraft("Production report dikhao")}
                    className="group rounded-full bg-gradient-to-r from-purple-100 to-purple-200 px-4 py-2 text-xs font-medium text-purple-700 shadow-sm transition-all hover:scale-105 hover:shadow-md active:scale-95 dark:from-purple-900/30 dark:to-purple-800/30 dark:text-purple-300"
                  >
                    <span className="flex items-center gap-1">
                      🏭 "Production report"
                    </span>
                  </button>
                  <button
                    onClick={() => setDraft("Low stock names and count")}
                    className="group rounded-full bg-gradient-to-r from-green-100 to-green-200 px-4 py-2 text-xs font-medium text-green-700 shadow-sm transition-all hover:scale-105 hover:shadow-md active:scale-95 dark:from-green-900/30 dark:to-green-800/30 dark:text-green-300"
                  >
                    <span className="flex items-center gap-1">
                      📦 "Low-stock items"
                    </span>
                  </button>
                  <button
                    onClick={() => setDraft("How much did we sell last month?")}
                    className="group rounded-full bg-gradient-to-r from-orange-100 to-orange-200 px-4 py-2 text-xs font-medium text-orange-700 shadow-sm transition-all hover:scale-105 hover:shadow-md active:scale-95 dark:from-orange-900/30 dark:to-orange-800/30 dark:text-orange-300"
                  >
                    <span className="flex items-center gap-1">
                      📋 "Sales last month"
                    </span>
                  </button>
                </div>
              </div>
            </div>
          )}
          
          {messages.map(message => (
            <div key={message.id} role={message.source === "assistant" ? "article" : undefined} aria-label={message.source === "assistant" ? "Assistant reply" : undefined} className={
              message.source === "user"
                ? "ml-8 animate-slideInRight rounded-2xl rounded-br-sm bg-gradient-to-br from-blue-500 to-blue-600 p-3 text-white shadow-md"
                : "mr-4 animate-slideInLeft rounded-2xl rounded-bl-sm border border-gray-200 bg-white p-3 shadow-sm dark:border-gray-700 dark:bg-gray-800"
            }>
              {message.source === "assistant" ? <ReplyText text={message.text} />
                : <p className="whitespace-pre-wrap break-words">{message.text}</p>}
              {message.details?.map(detail => (
                <details key={detail.label} className="mt-2">
                  <summary className="cursor-pointer font-medium text-blue-600 hover:text-blue-700 dark:text-blue-400">{detail.label}</summary>
                  <div className="mt-1 text-gray-700 dark:text-gray-300">
                    <ReplyText text={detail.lines.join("\n")} />
                  </div>
                </details>
              ))}
              {!!message.results?.length && <ul className="mt-2 space-y-2">
                {message.results.map(row => <li key={row.id}>
                  <Link className="font-medium text-blue-600 hover:underline dark:text-blue-400" to={row.href} onClick={() => changeOpen(false)}>{row.label}</Link>
                  {row.detail && <p className="text-xs text-gray-600 dark:text-gray-400">{row.detail}</p>}
                </li>)}
              </ul>}
              {message.checklist && <div className="mt-2 rounded-lg bg-blue-50 p-2 dark:bg-blue-900/20">
                <p className="font-medium text-gray-700 dark:text-gray-300">Transaction preview</p>
                <ul className="ml-4 list-disc text-xs text-gray-600 dark:text-gray-400">
                  {message.checklist.map(item => <li key={item}>{item}</li>)}
                </ul>
              </div>}
              {message.destination && <Link to={message.destination} onClick={() => changeOpen(false)}
                className="mt-2 inline-block rounded-md bg-blue-600 px-3 py-1.5 text-xs font-medium text-white shadow-sm transition-all hover:bg-blue-700 hover:shadow-md">
                {message.checklist ? "Continue to the ERP form" : "Open in MedTrack"}
              </Link>}
              {message.source === "assistant" && voice.canSpeak && (
                <div className="mt-2">
                  <Button type="button" variant="outline" size="sm" onClick={() => voice.speak(message.text, true)}>
                    <Volume2 aria-hidden="true" /> Play reply
                  </Button>
                </div>
              )}
              {message === latest && message.hasMore && !busy && (
                <Button type="button" variant="outline" size="sm" className="mt-2"
                  onClick={() => sendCommand("show more")}>
                  Show more low-stock items
                </Button>
              )}
              {message === latest && !busy && !!message.suggestedFollowups?.length && !pending?.choices.length && (
                <div className="mt-2 flex flex-wrap gap-1.5" aria-label="Suggested follow-ups">
                  {message.suggestedFollowups.map(followup => (
                    <button
                      key={followup}
                      type="button"
                      onClick={() => sendCommand(followup)}
                      className="rounded-full border border-blue-200 bg-blue-50/70 px-2.5 py-1 text-xs font-medium text-blue-700 transition-colors hover:bg-blue-100 dark:border-blue-800 dark:bg-blue-900/20 dark:text-blue-300 dark:hover:bg-blue-900/40"
                    >
                      {followup}
                    </button>
                  ))}
                </div>
              )}
              {message === latest && !busy && pending?.choices.length ? (
                <div className="mt-3 space-y-2">
                  <div className="flex flex-wrap gap-2">
                    {pending.choices.slice(0, 5).map(action => (
                      <Button key={action.id} variant="outline" size="sm" 
                        className="border-blue-300 text-blue-700 transition-all hover:bg-blue-50 hover:shadow-sm dark:border-blue-700 dark:text-blue-300 dark:hover:bg-blue-900/20"
                        onClick={() => choose(action)}>
                        {action.label}
                      </Button>
                    ))}
                  </div>
                  {pending.choices.length > 5 && <select aria-label="More assistant actions"
                    className="max-w-full rounded-md border border-gray-300 bg-white p-2 text-sm shadow-sm transition-all hover:border-gray-400 dark:border-gray-600 dark:bg-gray-800"
                    value="" onChange={event => {
                      const action = pending.choices.find(item => item.id === event.target.value)
                      if (action) choose(action)
                    }}>
                    <option value="">More actions…</option>
                    {pending.choices.slice(5).map(action => <option key={action.id} value={action.id}>{action.label}</option>)}
                  </select>}
                  {pending.learning_available ? <label className="flex items-center gap-2 text-xs">
                    <input type="checkbox" checked={remember} onChange={event => setRemember(event.target.checked)} 
                      className="h-4 w-4 rounded border-gray-300 text-blue-600 focus:ring-2 focus:ring-blue-500" />
                    <span className="text-gray-600 dark:text-gray-400">Remember this phrase for me</span>
                  </label> : <p className="text-xs text-gray-500 dark:text-gray-500">Saved learning is unavailable.</p>}
                </div>
              ) : null}
            </div>
          ))}
          {busy && (
            <div role="status" className="flex items-center gap-2 text-gray-600 dark:text-gray-400">
              <div className="h-2 w-2 animate-bounce rounded-full bg-blue-600" style={{ animationDelay: "0ms" }}></div>
              <div className="h-2 w-2 animate-bounce rounded-full bg-purple-600" style={{ animationDelay: "150ms" }}></div>
              <div className="h-2 w-2 animate-bounce rounded-full bg-pink-600" style={{ animationDelay: "300ms" }}></div>
              <span className="text-sm">Processing...</span>
            </div>
          )}
        </div>

        {/* Status Messages */}
        {(voice.captureStatus || voice.playbackStatus) && (
          <div role="status" className="flex shrink-0 items-center gap-2 rounded-lg bg-blue-50 p-2 text-xs text-blue-700 dark:bg-blue-900/20 dark:text-blue-300">
            <div className="h-2 w-2 animate-pulse rounded-full bg-blue-600"></div>
            {voice.captureStatus || voice.playbackStatus}
          </div>
        )}
        
        {(error || voice.voiceError || voice.playbackError) && (
          <div role="alert" className="flex shrink-0 items-center gap-2 rounded-lg bg-red-50 p-2 text-xs text-red-700 dark:bg-red-900/20 dark:text-red-300">
            <span className="text-base">⚠️</span>
            {error || voice.voiceError || voice.playbackError}
          </div>
        )}

        {/* Input Form with Enhanced Voice Button */}
        <form className="flex shrink-0 gap-2" onSubmit={submit}>
          <Input 
            value={draft} 
            maxLength={320} 
            disabled={busy} 
            onChange={event => setDraft(event.target.value)}
            aria-label="Assistant command" 
            placeholder={voice.listening ? "Listening..." : "Type or speak your command"}
            className="border-gray-300 shadow-sm transition-all focus:border-blue-500 focus:ring-2 focus:ring-blue-500 dark:border-gray-600"
          />
          {voice.canRecognize && (
            <Button 
              type="button" 
              variant="outline" 
              size="icon"
              disabled={busy || voice.voicePending} 
              aria-pressed={voice.listening}
              onClick={voice.toggleListening}
              aria-label={voice.openingMicrophone ? "Opening microphone" : voice.listening ? "Stop listening" : "Start voice input"}
              className={`shrink-0 transition-all ${
                voice.listening || voice.openingMicrophone
                  ? "animate-pulse border-red-500 bg-red-500 text-white shadow-lg hover:bg-red-600 dark:bg-red-600 dark:text-white"
                  : "border-blue-300 text-blue-600 shadow-sm hover:bg-blue-50 hover:shadow-md dark:border-blue-700 dark:text-blue-400"
              }`}
            >
              {voice.listening ? (
                <Mic className="h-5 w-5 animate-pulse" />
              ) : voice.openingMicrophone ? (
                <Mic className="h-5 w-5 animate-spin" />
              ) : (
                <Mic className="h-5 w-5" />
              )}
            </Button>
          )}
          <Button 
            type="submit" 
            size="icon" 
            disabled={busy || !draft.trim()} 
            aria-label="Send command"
            className="shrink-0 bg-gradient-to-r from-blue-600 to-purple-600 shadow-sm transition-all hover:shadow-md active:scale-95 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
          </Button>
        </form>
      </DialogContent>

      {/* Add custom animations */}
      <style dangerouslySetInnerHTML={{ __html: `
        @keyframes slideInRight {
          from {
            opacity: 0;
            transform: translateX(20px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
          }
        }
        @keyframes slideInLeft {
          from {
            opacity: 0;
            transform: translateX(-20px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
          }
        }
        .animate-slideInRight {
          animation: slideInRight 0.3s ease-out;
        }
        .animate-slideInLeft {
          animation: slideInLeft 0.3s ease-out;
        }
      `}} />
    </Dialog>
  )
}
