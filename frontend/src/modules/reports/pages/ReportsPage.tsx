import { lazy, Suspense, useMemo, useState } from "react"
import { useNavigate, useSearchParams, Link } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { ArrowRight, BarChart3, CalendarDays, ChartNoAxesColumnIncreasing, Download, LayoutGrid, RefreshCw, Search, Table2, TriangleAlert, X } from "lucide-react"
import { isAxiosError } from "axios"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { usePermissions } from "@/hooks/usePermissions"
import { useAuthStore } from "@/app/store/authStore"
import apiClient from "@/services/api-client"
import { cn } from "@/lib/utils"
import { MetricStrip, ReportChart, ReportDetailsTable } from "../components/ReportVisuals"
import { allowedReportModules, reportHref, selectReport, type ReportDefinition, type ReportModuleId } from "../utils/reportCatalog"
import { apiReportParams, defaultFilters, filtersValid, localDate, type ReportFilters } from "../utils/reportFilters"
import { buildReportView, formatReportValue, reportCsv } from "../utils/reportView"

const BOMCostAnalysisReport = lazy(() => import("./BOMCostAnalysisReport").then(module => ({default:module.BOMCostAnalysisReport})))
const selectClass = "h-10 w-full rounded-xl border border-border bg-card px-3 text-sm text-foreground"

function LoadingReport() {
  return <div role="status" aria-label="Loading report" className="space-y-4">
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[1,2,3,4].map(value=><div key={value} className="h-28 animate-pulse rounded-2xl border border-border bg-muted"/>)}</div>
    <div className="grid gap-4 lg:grid-cols-2">{[1,2].map(value=><div key={value} className="h-72 animate-pulse rounded-2xl border border-border bg-muted"/>)}</div>
  </div>
}

function ReportFilterBar({ report, draft, applied, setDraft, onApply }: {report:ReportDefinition;draft:ReportFilters;applied:ReportFilters;setDraft:(next:ReportFilters)=>void;onApply:()=>void}) {
  const kind=report.filter??"none"
  if(kind==="none") return null
  const valid=filtersValid(kind,draft)
  const changed=JSON.stringify(draft)!==JSON.stringify(applied)
  const set=(key:keyof ReportFilters,value:string)=>setDraft({...draft,[key]:value})
  const dateRange=kind==="range"||kind==="output"||kind==="profit-range"
  function preset(days:number) {
    const today=new Date(); const start=new Date(today); start.setDate(start.getDate()-days+1)
    setDraft({...draft,from:localDate(start),to:localDate(today)})
  }
  return <form onSubmit={event=>{event.preventDefault();if(valid) onApply()}} className="rounded-2xl border border-border bg-card p-4">
    <div className="flex flex-wrap items-end gap-3">
      {dateRange&&<>
        <label className="min-w-[130px] flex-1 space-y-1.5 text-xs font-medium text-muted-foreground">From
          <Input aria-label="From date" className="h-10" type="date" value={draft.from} max={draft.to||undefined} onChange={event=>set("from",event.target.value)}/></label>
        <label className="min-w-[130px] flex-1 space-y-1.5 text-xs font-medium text-muted-foreground">To
          <Input aria-label="To date" className="h-10" type="date" value={draft.to} min={draft.from||undefined} onChange={event=>set("to",event.target.value)}/></label>
        <div className="flex flex-wrap items-center gap-1.5"><Button variant="outline" type="button" size="sm" onClick={()=>preset(30)}>Last 30 days</Button><Button variant="outline" type="button" size="sm" onClick={()=>preset(90)}>Last 90 days</Button>{kind==="profit-range"&&<Button variant="outline" type="button" size="sm" onClick={()=>setDraft({...draft,from:"",to:""})}>All time</Button>}</div>
      </>}
      {kind==="output"&&<label className="min-w-[110px] flex-1 space-y-1.5 text-xs font-medium text-muted-foreground">Group by
        <select aria-label="Group by" className={selectClass} value={draft.period} onChange={event=>set("period",event.target.value)}>{["daily","weekly","monthly"].map(period=><option key={period} value={period}>{period[0].toUpperCase()+period.slice(1)}</option>)}</select></label>}
      {kind==="as-of"&&<label className="min-w-[140px] space-y-1.5 text-xs font-medium text-muted-foreground">As of
        <Input aria-label="As of date" type="date" className="h-10" value={draft.to} onChange={event=>set("to",event.target.value)}/></label>}
      {kind==="months"&&<label className="w-48 space-y-1.5 text-xs font-medium text-muted-foreground">Time window
        <select aria-label="Time window" className={selectClass} value={draft.months} onChange={event=>set("months",event.target.value)}>{[1,3,6,12,24].map(months=><option key={months} value={months}>{months} {months===1?"month":"months"}</option>)}</select></label>}
      {kind==="threshold"&&<label className="w-48 space-y-1.5 text-xs font-medium text-muted-foreground">Remaining stock (%) ≤
        <Input aria-label="Remaining stock threshold" type="number" min={0} max={100} step="any" className="h-10" value={draft.threshold} onChange={event=>set("threshold",event.target.value)}/></label>}
      <Button type="submit" disabled={!valid||!changed} className="h-10">Apply filters</Button>
    </div>
    {!valid&&<p role="alert" className="mt-2 text-xs text-destructive">Enter valid filters. The start date must not be after the end date.</p>}
    {valid&&changed&&<p className="mt-2 text-xs text-muted-foreground">Apply your changes to refresh this report.</p>}
  </form>
}

function ReportWorkspace({ report, moduleId, initialParams }: {report:ReportDefinition;moduleId:ReportModuleId;initialParams:URLSearchParams}) {
  const kind=report.filter??"none"
  const [draft,setDraft]=useState(()=>defaultFilters(kind,initialParams))
  const [applied,setApplied]=useState(draft)
  const [viewMode,setViewMode]=useState<"visual"|"table">("visual")
  const tenantId=useAuthStore(state=>state.tenant_id)
  const userId=useAuthStore(state=>state.user?.id)
  const params=apiReportParams(kind,applied)
  const query=useQuery({
    queryKey:["report-workspace",tenantId,userId,report.id,params],
    queryFn:async({signal})=>(await apiClient.get<unknown>(`/reports${report.path}`,{params,signal})).data,
    enabled:!!report.path&&filtersValid(kind,applied),
    staleTime:45_000,
    retry:(failureCount,error)=>failureCount<1&&(!isAxiosError(error)||!error.response||error.response.status>=500),
  })
  const model=useMemo(()=>query.data===undefined?null:buildReportView(report.id,query.data),[report.id,query.data])
  const scope=kind==="range"||kind==="output"?`${formatReportValue(applied.from,"date")} – ${formatReportValue(applied.to,"date")}${kind==="output"?` · ${applied.period}`:""}`
    :kind==="profit-range"?`${applied.from?formatReportValue(applied.from,"date"):"All history"} – ${applied.to?formatReportValue(applied.to,"date"):"Today"}`
    :kind==="as-of"?`As of ${formatReportValue(applied.to,"date")}`
    :kind==="months"?`Last ${applied.months} months`
    :kind==="threshold"?`Remaining quantity ≤ ${applied.threshold}%`:report.scope
  function exportReport(){
    if(!model) return
    const blob=new Blob([reportCsv(model,{report:report.title,scope})],{type:"text/csv;charset=utf-8"})
    const url=URL.createObjectURL(blob)
    const anchor=document.createElement("a");anchor.href=url;anchor.download=`medtrack-${report.id}-${localDate(new Date())}.csv`
    document.body.append(anchor);anchor.click();anchor.remove();setTimeout(()=>URL.revokeObjectURL(url),0)
  }
  const detailReports=[["cycle-time","Cycle time","Completion time by product"],["qc-rate","QC pass / fail","Inspection breakdown by product"],["output","Production output","Planned vs actual quantities"],["material-variance","Material variance","Consumption vs plan"]]
  return <div className="space-y-4">
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0"><h2 className="text-xl font-semibold tracking-tight sm:text-2xl">{report.title}</h2><p className="mt-1 text-sm text-muted-foreground">{report.description}</p>
        <p className="mt-2 flex items-center gap-1.5 text-xs font-medium text-primary"><CalendarDays className="h-3.5 w-3.5 shrink-0"/>{scope}</p></div>
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex items-center rounded-xl border border-border bg-card p-1" aria-label="Report display">
          <button type="button" aria-pressed={viewMode==="visual"} onClick={()=>setViewMode("visual")} className={cn("flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold",viewMode==="visual"?"bg-primary/10 text-primary":"text-muted-foreground")}><BarChart3 className="h-4 w-4"/>Visual</button>
          <button type="button" aria-pressed={viewMode==="table"} onClick={()=>setViewMode("table")} className={cn("flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold",viewMode==="table"?"bg-primary/10 text-primary":"text-muted-foreground")}><Table2 className="h-4 w-4"/>Table</button>
        </div>
        <Button variant="outline" size="sm" onClick={()=>query.refetch()} disabled={query.isFetching}><RefreshCw className={cn("h-4 w-4",query.isFetching&&"animate-spin")}/>Refresh</Button>
        <Button size="sm" onClick={exportReport} disabled={!model||query.isError||query.isFetching}><Download className="h-4 w-4"/>Export CSV</Button>
      </div>
    </header>
    <ReportFilterBar report={report} draft={draft} applied={applied} setDraft={setDraft} onApply={()=>setApplied({...draft})}/>
    {report.id==="manufacturing-kpis"&&<div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4" aria-label="Manufacturing detailed reports">
      {detailReports.map(([id,title,desc])=><Link key={id} to={`${reportHref(moduleId,id)}&date_from=${applied.from}&date_to=${applied.to}`} className="group flex min-w-0 items-center gap-3 rounded-xl border border-border bg-card p-3 hover:border-primary/50"><div className="rounded-lg bg-primary/10 p-2 text-primary"><ChartNoAxesColumnIncreasing className="h-4 w-4"/></div><div className="min-w-0 flex-1"><p className="text-sm font-semibold">{title}</p><p className="text-xs text-muted-foreground">{desc}</p></div><ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground group-hover:text-primary"/></Link>)}
    </div>}
    {!filtersValid(kind,applied)?<p className="rounded-xl border border-border bg-card p-5 text-sm text-muted-foreground">Apply valid filters to load this report.</p>:query.isPending?<LoadingReport/>:query.isError&&!model?<div role="alert" className="flex flex-wrap items-start gap-3 rounded-2xl border border-border bg-card p-6"><TriangleAlert className="h-5 w-5 shrink-0 text-amber-600"/><div className="flex-1"><h3 className="font-semibold">Report unavailable</h3><p className="mt-1 text-sm text-muted-foreground">{isAxiosError(query.error)&&query.error.response?.status===403?"Your account does not have access to this report. Contact your workspace administrator.":"The report could not be loaded. Check your connection or try refreshing."}</p></div><Button variant="outline" size="sm" onClick={()=>query.refetch()}>Try again</Button></div>
      :!model?<p role="alert" className="rounded-2xl border border-border bg-card p-6 text-sm text-muted-foreground">This report returned an unexpected response. Refresh or contact support.</p>
      :<>
        {query.isError&&<p role="alert" className="rounded-xl border border-amber-500/40 bg-card p-3 text-sm text-amber-700">Refresh failed. Showing previously fetched data for these filters.</p>}
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <span>{query.isFetching?"Refreshing report…":`Fetched ${new Date(query.dataUpdatedAt).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"})}`}</span>
          <span>{viewMode==="visual"?"Summary, charts and detailed data":"Detailed data"}</span>
        </div>
        {viewMode==="visual"&&<MetricStrip metrics={model.metrics}/>}
        {model.empty?<div className="rounded-2xl border border-dashed border-border bg-card p-8 text-center"><BarChart3 className="mx-auto mb-3 h-8 w-8 text-muted-foreground"/><h3 className="font-semibold">No records for this report</h3><p className="mt-1 text-sm text-muted-foreground">There is no matching data in this scope. {kind!=="none"?"Try different filters.":"Records will appear when available."}</p></div>:viewMode==="visual"&&<>
          <div className={cn("grid min-w-0 gap-4",model.charts.length>1&&"xl:grid-cols-2")}>
            {model.charts.map((chart)=><ReportChart key={`${report.id}-${chart.title}`} spec={chart}/>)}
          </div>
        </>}
        {model.note&&<p className="rounded-xl border border-border bg-card/80 px-4 py-3 text-xs leading-relaxed text-muted-foreground">{model.note}</p>}
        {model.tables.map(table=><ReportDetailsTable key={`${report.id}-${table.title}-${JSON.stringify(params)}`} spec={table}/>)}
      </>}
  </div>
}

export default function ReportsPage({ initialModule, initialReport }: {initialModule?:ReportModuleId;initialReport?:string}={}) {
  const [searchParams]=useSearchParams()
  const navigate=useNavigate()
  const {hasPermission}=usePermissions()
  const [search,setSearch]=useState("")
  const modules=allowedReportModules(hasPermission)
  const requestedModule=initialModule??searchParams.get("module")
  const requestedReport=initialReport??searchParams.get("report")
  const unavailable=!!requestedModule&&!modules.some(module=>module.id===requestedModule)
  const active=selectReport(modules,requestedModule,requestedReport)
  const allReports=modules.flatMap(module=>module.reports.map(report=>({module,report})))
  const term=search.trim().toLocaleLowerCase()
  const results=term?allReports.filter(({module,report})=>[module.label,report.title,report.description].join(" ").toLocaleLowerCase().includes(term)):allReports
  function select(moduleId:ReportModuleId,reportId:string) {
    setSearch("");navigate(reportHref(moduleId,reportId))
  }
  return <main className="min-w-0 space-y-5 pb-4">
    <div className="flex flex-wrap items-center justify-between gap-4">
      <div className="flex min-w-0 items-center gap-3">
        <div className="erp-brand-gradient grid h-12 w-12 shrink-0 place-items-center rounded-2xl text-white shadow-sm"><BarChart3 className="h-6 w-6"/></div>
        <div><h1 className="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">Reports & Analytics</h1><p className="mt-1 text-sm text-muted-foreground">Business performance, operational trends and detailed reports.</p></div>
      </div>
      <div className="relative w-full sm:max-w-[320px]"><Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"/><Input aria-label="Search reports" placeholder="Find a report…" value={search} className="pl-9 pr-9" onChange={event=>setSearch(event.target.value)}/>{search&&<button aria-label="Clear report search" onClick={()=>setSearch("")} className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground"><X className="h-4 w-4"/></button>}</div>
    </div>
    {term?<section className="rounded-2xl border border-border bg-card p-4" aria-label="Report search results">
      <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold">Search results</h2><span className="text-xs text-muted-foreground">{results.length} reports</span></div>
      {!results.length?<p className="p-3 text-sm text-muted-foreground">No authorized reports match your search.</p>:<div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">{results.map(({module,report})=><button type="button" key={report.id} onClick={()=>select(module.id,report.id)} className="flex min-w-0 items-center gap-3 rounded-xl border border-border p-3 text-left hover:bg-muted"><module.icon className="h-5 w-5 shrink-0 text-primary"/><div className="min-w-0 flex-1"><p className="font-semibold text-sm">{report.title}</p><p className="truncate text-xs text-muted-foreground">{module.label} · {report.description}</p></div><ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground"/></button>)}</div>}
    </section>:null}
    {unavailable&&modules.length>0&&<p role="status" className="rounded-xl border border-border bg-card p-3 text-sm text-muted-foreground">That report category is not available to your account. Showing an authorized report instead.</p>}
    {!active?<section className="rounded-2xl border border-border bg-card p-8 text-center"><LayoutGrid className="mx-auto mb-3 h-8 w-8 text-muted-foreground"/><h2 className="font-semibold">No reports available</h2><p className="mt-1 text-sm text-muted-foreground">Contact your administrator for reporting permissions.</p></section>:<>
      <nav aria-label="Report modules" className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
        {modules.map(module=>{const selected=active.module.id===module.id;return <button key={module.id} type="button" aria-pressed={selected} onClick={()=>select(module.id,module.reports[0].id)} className={cn("flex min-w-0 items-center gap-3 rounded-2xl border px-3 py-3.5 text-left transition-colors",selected?"border-primary/60 bg-primary/10 shadow-sm":"border-border bg-card hover:border-primary/40")}>
          <div className={cn("grid h-9 w-9 shrink-0 place-items-center rounded-xl",selected?"erp-brand-gradient text-white":"bg-muted text-muted-foreground")}><module.icon className="h-5 w-5"/></div><div className="min-w-0"><p className={cn("break-words text-sm font-semibold",selected?"text-primary":"text-foreground")}>{module.label}</p><p className="text-xs text-muted-foreground">{module.reports.length} {module.reports.length===1?"report":"reports"}</p></div>
        </button>})}
      </nav>
      <nav aria-label={`${active.module.label} reports`} className="flex flex-wrap items-center gap-2 rounded-2xl border border-border bg-card p-3">
        <span className="hidden px-1 text-xs font-medium text-muted-foreground sm:inline">Select report</span>
        {active.module.reports.map(item=><button type="button" key={item.id} aria-pressed={item.id===active.report.id} onClick={()=>select(active.module.id,item.id)} title={item.description} className={cn("rounded-lg border px-3 py-2 text-xs font-medium transition-colors",item.id===active.report.id?"border-primary/30 bg-primary/10 text-primary":"border-transparent text-muted-foreground hover:bg-muted hover:text-foreground")}>{item.title}</button>)}
      </nav>
      <div className="min-w-0">
        {active.report.id==="bom-cost"?<section className="rounded-2xl border border-border bg-card p-4 sm:p-5"><Suspense fallback={<LoadingReport/>}><BOMCostAnalysisReport/></Suspense></section>
          :<ReportWorkspace key={`${active.report.id}-${searchParams.get("date_from")??""}-${searchParams.get("date_to")??""}`} report={active.report} moduleId={active.module.id} initialParams={searchParams}/>}
      </div>
    </>}
  </main>
}
