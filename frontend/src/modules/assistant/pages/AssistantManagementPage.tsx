import { useState, type FormEvent, type ReactNode } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/hooks/useAuth"
import { usePermissions } from "@/hooks/usePermissions"
import { extractErrorMessage } from "@/services/api-client"
import { assistantApi } from "../services/assistantApi"
import type { KnowledgeEntry, KnowledgeKind } from "../types/assistantTypes"

type Tab = "knowledge" | "unrecognized" | "models"
const tabs: { id: Tab; label: string }[] = [
  { id: "knowledge", label: "Knowledge base" },
  { id: "unrecognized", label: "Unrecognized commands" },
  { id: "models", label: "Model versions" },
]
const kinds: { id: KnowledgeKind; label: string }[] = [
  { id: "pattern", label: "Command pattern" },
  { id: "synonym", label: "Synonym" },
  { id: "article", label: "Knowledge article" },
]

export default function AssistantManagementPage(): ReactNode {
  const { user } = useAuth()
  const { hasPermission } = usePermissions()
  const authorized = hasPermission("rbac:write")
  const [tab, setTab] = useState<Tab>("knowledge")
  const [kind, setKind] = useState<KnowledgeKind>("pattern")
  const [phrase, setPhrase] = useState("")
  const [value, setValue] = useState("")
  const [reviewActions, setReviewActions] = useState<Record<string, string>>({})
  const queryClient = useQueryClient()
  const queryKey = ["assistant-administration", user?.id]
  const administration = useQuery({ queryKey, queryFn: assistantApi.administration, enabled: authorized, retry: false })
  const mutation = useMutation({
    mutationFn: (work: () => Promise<unknown>) => work(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey }),
  })

  if (!authorized) return <p role="alert">You do not have access to Assistant Management.</p>

  const data = administration.data
  const entries = data ? { pattern: data.patterns, synonym: data.synonyms, article: data.articles } : null
  const actions = data?.actions ?? []
  const labels = new Map(actions.map(action => [action.id, action.label]))
  const busy = mutation.isPending

  function save(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    if (!phrase.trim() || !value.trim()) return
    mutation.mutate(() => assistantApi.saveKnowledge(kind, { phrase, value }), {
      onSuccess: () => {
        setPhrase("")
        setValue("")
      },
    })
  }

  function edit(kind: KnowledgeKind, entry: KnowledgeEntry): void {
    setKind(kind)
    setPhrase(entry.phrase)
    setValue(entry.value)
  }

  return (
    <section className="space-y-5">
      <h1 className="text-2xl font-semibold">Assistant Management</h1>
      <p className="text-sm text-muted-foreground">
        Everyday commands work automatically. Use the knowledge base for company terminology and internal answers.
      </p>
      <div className="flex flex-wrap gap-2" aria-label="Assistant Management sections">
        {tabs.map(item => <Button key={item.id} variant={item.id === tab ? "default" : "outline"}
          aria-pressed={item.id === tab} onClick={() => setTab(item.id)}>{item.label}</Button>)}
      </div>
      {administration.isPending && <p role="status">Loading assistant settings…</p>}
      {administration.isError && <div role="alert" className="space-y-2 text-destructive">
        <p>{extractErrorMessage(administration.error, "Assistant settings could not be loaded.")}</p>
        <Button variant="outline" onClick={() => void administration.refetch()}>Retry</Button>
      </div>}
      {mutation.isError && <p role="alert" className="text-destructive">{extractErrorMessage(mutation.error)}</p>}
      {data && tab === "knowledge" && entries && (
        <div className="space-y-6">
          <form className="grid max-w-2xl gap-3 rounded-lg border bg-card p-4" onSubmit={save}>
            <label className="grid gap-1 text-sm">Entry type
              <select className="rounded border bg-background p-2" value={kind}
                onChange={event => {
                  const next = kinds.find(item => item.id === event.target.value)
                  if (next) setKind(next.id)
                  setValue("")
                }}>
                {kinds.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
              </select>
            </label>
            <label className="grid gap-1 text-sm">Phrase
              <Input required value={phrase} maxLength={320} onChange={event => setPhrase(event.target.value)} />
            </label>
            <label className="grid gap-1 text-sm">
              {kind === "pattern" ? "Action" : kind === "synonym" ? "Canonical phrase" : "Answer"}
              {kind === "pattern" ? <select required className="rounded border bg-background p-2" value={value}
                onChange={event => setValue(event.target.value)}>
                <option value="">Choose an action</option>
                {actions.map(action => <option key={action.id} value={action.id}>{action.label}</option>)}
              </select> : <textarea required className="min-h-16 rounded border bg-background p-2" value={value}
                maxLength={kind === "synonym" ? 320 : 2000} onChange={event => setValue(event.target.value)} />}
            </label>
            <Button type="submit" disabled={busy} className="justify-self-start">Save entry</Button>
          </form>

          {kinds.map(item => <section key={item.id} className="space-y-2">
            <h2 className="text-lg font-medium">{item.label === "Knowledge article" ? "Knowledge articles" : item.label + "s"}</h2>
            {!entries[item.id].length && <p className="text-sm text-muted-foreground">No entries yet.</p>}
            <ul className="space-y-2">
              {entries[item.id].map(entry => <li key={entry.phrase} className="flex flex-wrap items-center gap-3 rounded border p-3">
                <div className="min-w-0 flex-1 break-words text-sm">
                  <p className="font-medium">{entry.phrase}</p>
                  <p className="whitespace-pre-wrap text-muted-foreground">{item.id === "pattern" ? labels.get(entry.value) ?? entry.value : entry.value}</p>
                </div>
                <Button size="sm" variant="outline" onClick={() => edit(item.id, entry)}>Edit</Button>
                <Button size="sm" variant="outline" disabled={busy}
                  onClick={() => mutation.mutate(() => assistantApi.archiveKnowledge(item.id, entry.phrase))}>Archive</Button>
              </li>)}
            </ul>
          </section>)}
        </div>
      )}
      {data && tab === "unrecognized" && (
        <ul className="space-y-2">
          {!data.unrecognized.length && <li className="text-sm text-muted-foreground">No unrecognized commands yet.</li>}
          {data.unrecognized.map(item => {
            const canReview = item.status === "pending" || item.status === "confirmed"
            const actionId = reviewActions[item.id] ?? item.action_id ?? ""
            return <li key={item.id} className="space-y-2 rounded border p-3">
              <p className="break-words font-medium">{item.phrase}</p>
              <p className="text-sm capitalize text-muted-foreground">{item.status} · {new Date(item.created_at).toLocaleString()}</p>
              {canReview && <div className="flex flex-wrap gap-2">
                <select className="max-w-full rounded border bg-background p-2 text-sm" aria-label={`Action for ${item.phrase}`}
                  value={actionId} onChange={event => setReviewActions(previous => ({ ...previous, [item.id]: event.target.value }))}>
                  <option value="">Choose an action</option>
                  {actions.map(action => <option key={action.id} value={action.id}>{action.label}</option>)}
                </select>
                <Button size="sm" disabled={busy || !actionId}
                  onClick={() => mutation.mutate(() => assistantApi.review(item.id, actionId))}>Approve for tenant</Button>
                <Button size="sm" variant="outline" disabled={busy}
                  onClick={() => mutation.mutate(() => assistantApi.review(item.id))}>Dismiss</Button>
              </div>}
            </li>
          })}
        </ul>
      )}
      {data && tab === "models" && (
        <div className="space-y-3">
          <Button disabled={busy} onClick={() => mutation.mutate(assistantApi.train)}>Train new version</Button>
          {!data.models.length && <p className="text-sm text-muted-foreground">The built-in model is active. No tenant model versions have been trained.</p>}
          <ul className="space-y-2">
            {data.models.map((model, index) => <li key={model.version} className="space-y-1 rounded border p-3 text-sm">
              <p className="break-all font-medium">{model.version}{index === 0 && " · Active"}</p>
              <p className="text-muted-foreground">{model.algorithm} · {model.sample_count} training phrases</p>
            </li>)}
          </ul>
        </div>
      )}
    </section>
  )
}
