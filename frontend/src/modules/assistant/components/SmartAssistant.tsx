import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react"
import { Bot, Mic, MicOff, Send } from "lucide-react"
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
import { assistantDestinations, findGuideTargets, searchErp } from "../services/erpActions"
import { workOrderGuidance, workOrderPageId } from "../services/workOrderGuidance"
import { workflowHelp } from "../services/workflowHelp"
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
  const nextId = useRef(0)
  const inFlight = useRef(false)
  const thread = useRef<HTMLDivElement>(null)
  const latest = messages[messages.length - 1]
  const pending = latest?.response
  const voice = useAssistantVoice(setDraft, open)

  useEffect(() => {
    if (open && thread.current) thread.current.scrollTop = thread.current.scrollHeight
  }, [busy, messages, open])

  function append(message: Omit<Message, "id">): void {
    const id = ++nextId.current
    setMessages(previous => [...previous.slice(-39), { ...message, id }])
    if (message.source === "assistant") voice.speak(message.text)
  }

  async function handleResponse(response: AssistantResponse, confirmed = false): Promise<void> {
    if (response.kind === "answer" && response.answer) {
      append({ source: "assistant", text: response.answer })
      if (response.action?.kind === "report") {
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
    const saved = response.learned
      ? confirmed ? "Saved to your command patterns. " : "Recognized a saved command. "
      : ""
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
    const text = draft.trim()
    if (!text || inFlight.current) return
    void perform(async () => {
      const reply = await assistantApi.command(text, {
        ...context,
        ...(currentWorkOrder && { current_work_order_id: currentWorkOrder }),
        ...((bomContext.bomId || bomContext.productId) && { catalog_context: true }),
      })
      append({ source: "user", text })
      setDraft("")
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

  return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogTrigger asChild>
        <Button
          className="fixed bottom-20 left-3 z-40 gap-2 rounded-full shadow-lg md:bottom-6 md:left-auto md:right-6"
          aria-label="Open MedTrack Assistant"
        >
          <Bot className="h-5 w-5" aria-hidden="true" />
          <span className="hidden sm:inline">Assistant</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="flex max-h-[90dvh] w-[calc(100%-1rem)] max-w-xl flex-col gap-3 overflow-hidden rounded-xl sm:w-full">
        <DialogHeader className="shrink-0 pr-6">
          <DialogTitle>MedTrack Assistant</DialogTitle>
          <DialogDescription>Ask how to use MedTrack, look up ERP details, or start a transaction.</DialogDescription>
        </DialogHeader>
        <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted-foreground">
          {voice.canRecognize && <label className="flex items-center gap-2">Voice language
            <select className="rounded border bg-background p-1 text-foreground" value={voice.language}
              onChange={event => voice.setLanguage(event.target.value === "hi-IN" ? "hi-IN" : "en-IN")}
              disabled={voice.listening || voice.openingMicrophone || voice.voicePending}>
              <option value="en-IN">English / Hinglish</option>
              <option value="hi-IN">Hindi</option>
            </select>
          </label>}
          {voice.canSpeak && <label className="flex items-center gap-2">
            <input type="checkbox" checked={voice.readReplies} onChange={event => voice.changeReadReplies(event.target.checked)} />
            Read replies aloud
          </label>}
          {hasPermission("rbac:write") && (
            <Link className="text-primary underline-offset-4 hover:underline" to="/settings/assistant" onClick={() => changeOpen(false)}>
              Assistant Management
            </Link>
          )}
        </div>
        <div ref={thread} className="min-h-28 flex-1 space-y-3 overflow-y-auto overscroll-contain pr-1 text-sm" role="log" aria-label="Conversation">
          {!messages.length && <p className="text-muted-foreground">Try “search SO-123”, “stock dikhao”, or “खरीद आदेश बनाओ”.</p>}
          {messages.map(message => (
            <div key={message.id} className={message.source === "user"
              ? "ml-8 rounded-lg bg-primary/10 p-3"
              : "mr-4 rounded-lg border bg-muted/30 p-3"}>
              <p className="whitespace-pre-wrap break-words">{message.text}</p>
              {message.details?.map(detail => (
                <details key={detail.label} className="mt-2">
                  <summary className="cursor-pointer font-medium text-primary">{detail.label}</summary>
                  <p className="mt-1 whitespace-pre-wrap break-words">{detail.lines.join("\n")}</p>
                </details>
              ))}
              {!!message.results?.length && <ul className="mt-2 space-y-2">
                {message.results.map(row => <li key={row.id}>
                  <Link className="font-medium text-primary hover:underline" to={row.href} onClick={() => changeOpen(false)}>{row.label}</Link>
                  {row.detail && <p className="text-xs text-muted-foreground">{row.detail}</p>}
                </li>)}
              </ul>}
              {message.checklist && <div className="mt-2">
                <p className="font-medium">Transaction preview</p>
                <ul className="ml-4 list-disc text-muted-foreground">
                  {message.checklist.map(item => <li key={item}>{item}</li>)}
                </ul>
              </div>}
              {message.destination && <Link to={message.destination} onClick={() => changeOpen(false)}
                className="mt-2 inline-block font-medium text-primary hover:underline">
                {message.checklist ? "Continue to the ERP form" : "Open module"}
              </Link>}
              {message === latest && !busy && pending?.choices.length ? (
                <div className="mt-2 space-y-2">
                  <div className="flex flex-wrap gap-2">
                    {pending.choices.slice(0, 5).map(action => (
                      <Button key={action.id} variant="outline" size="sm" onClick={() => choose(action)}>{action.label}</Button>
                    ))}
                  </div>
                  {pending.choices.length > 5 && <select aria-label="More assistant actions"
                    className="max-w-full rounded border bg-background p-2"
                    value="" onChange={event => {
                      const action = pending.choices.find(item => item.id === event.target.value)
                      if (action) choose(action)
                    }}>
                    <option value="">More actions…</option>
                    {pending.choices.slice(5).map(action => <option key={action.id} value={action.id}>{action.label}</option>)}
                  </select>}
                  {pending.learning_available ? <label className="flex items-center gap-2 text-xs">
                    <input type="checkbox" checked={remember} onChange={event => setRemember(event.target.checked)} />
                    Remember this phrase for me
                  </label> : <p className="text-xs text-muted-foreground">Saved learning is unavailable.</p>}
                </div>
              ) : null}
            </div>
          ))}
          {busy && <p role="status">Working on your request…</p>}
        </div>
        {(voice.captureStatus || voice.playbackStatus) && <p role="status" className="shrink-0 text-xs text-muted-foreground">
          {voice.captureStatus || voice.playbackStatus}
        </p>}
        {(error || voice.voiceError || voice.playbackError) && (
          <p role="alert" className="shrink-0 text-sm text-destructive">{error || voice.voiceError || voice.playbackError}</p>
        )}
        <form className="flex shrink-0 gap-2" onSubmit={submit}>
          <Input value={draft} maxLength={320} disabled={busy} onChange={event => setDraft(event.target.value)}
            aria-label="Assistant command" placeholder="Type a command" />
          {voice.canRecognize && <Button type="button" variant="outline" size="icon"
            disabled={busy || voice.voicePending} aria-pressed={voice.listening}
            onClick={voice.toggleListening}
            aria-label={voice.openingMicrophone ? "Cancel opening microphone" : voice.listening ? "Stop listening" : "Start voice input"}>
            {voice.listening || voice.openingMicrophone ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
          </Button>}
          <Button type="submit" size="icon" disabled={busy || !draft.trim()} aria-label="Send command">
            <Send className="h-4 w-4" />
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
