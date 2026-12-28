import { lazy, Suspense, useMemo, useState } from "react"
import { BarChart3, ArrowDown, ArrowUp, ChevronsUpDown, ChevronLeft, ChevronRight, Search } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"
import { formatReportValue, numeric, type ChartSpec, type Metric, type TableSpec, type Column } from "../utils/reportView"

const CartesianReport = lazy(() => import("./CartesianReport"))

const PALETTE = ["hsl(var(--primary))", "#0d9488", "#d97706", "#7c3aed", "#dc2626", "#0284c7", "#8796ac", "#c026d3"]
function segmentColor(label: string, index: number) {
  if (/fail|reject|scrap|cancel|risk|overdue/i.test(label)) return "#dc2626"
  if (/pass|complete|deliver|accept|not flagged/i.test(label)) return "#16a34a"
  if (/pending|hold|partial|progress/i.test(label)) return "#d97706"
  return PALETTE[index % PALETTE.length]
}

export function MetricStrip({ metrics }: { metrics: Metric[] }) {
  return <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
    {metrics.map((metric, index) => <div key={metric.label} className={cn(
      "relative min-w-0 overflow-hidden rounded-2xl border border-border p-4 sm:p-5",
      index === 0 ? "erp-brand-gradient text-white border-transparent" : "bg-card text-card-foreground"
    )}>
      <div className={cn("text-sm font-medium", index===0 ? "text-white/90" : "text-muted-foreground")}>{metric.label}</div>
      <div className={cn("mt-2 break-words text-2xl font-bold tracking-tight tabular-nums sm:text-[26px]", index !== 0 && metric.value !== null && metric.value !== undefined && (metric.tone==="negative" ? "text-destructive" : metric.tone==="warning" ? "text-amber-700" : metric.tone==="positive" ? "text-emerald-700" : "text-foreground"))}>
        {formatReportValue(metric.value, metric.kind)}
      </div>
      {metric.detail && <p className={cn("mt-2 text-xs leading-relaxed", index===0 ? "text-white/80" : "text-muted-foreground")}>{metric.detail}</p>}
    </div>)}
  </div>
}

function EmptyChart() {
  return <div className="flex min-h-48 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border p-5 text-center text-sm text-muted-foreground">
    <BarChart3 className="h-7 w-7 opacity-60" />
    <p>No chartable values for this report.</p>
  </div>
}

function Donut({ spec }: { spec: ChartSpec }) {
  const key = spec.series[0].key
  const items = spec.points.map((point,index) => ({ label:point.label, value:numeric(point[key]), color:segmentColor(point.label,index) })).filter(item=>item.value!==null && item.value>=0)
  const total = items.reduce((value,item)=>value+(item.value??0),0)
  if(total<=0) return <EmptyChart/>
  let offset=0
  const gradient=items.filter(item=>item.value!>0).map(item=>{
    const start=offset; offset += item.value!/total*100
    return `${item.color} ${start}% ${offset}%`
  }).join(", ")
  return <div className="flex min-h-[244px] flex-col items-center justify-center gap-6 sm:flex-row">
    <div className="relative flex h-44 w-44 shrink-0 items-center justify-center rounded-full" style={{background:`conic-gradient(${gradient})`}} aria-hidden="true">
      <div className="absolute inset-[15%] flex flex-col items-center justify-center rounded-full bg-card p-3">
        <span className="text-3xl font-bold tabular-nums text-foreground">{formatReportValue(total,"number",true)}</span>
        <span className="text-xs text-muted-foreground">Total count</span>
      </div>
    </div>
    <div className="w-full min-w-0 flex-1 space-y-2.5" aria-label="Chart breakdown">
      {items.map((item,index)=><div key={`${item.label}-${index}`} className="grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-2 text-sm">
        <span className="flex min-w-0 items-center gap-2"><i className="h-2.5 w-2.5 shrink-0 rounded-full" style={{background:item.color}}/><span className="break-words">{item.label}</span></span>
        <span className="font-semibold tabular-nums">{formatReportValue(item.value,spec.unit)}</span>
        <span className="w-12 text-right text-xs tabular-nums text-muted-foreground">{formatReportValue(item.value!/total*100,"percent")}</span>
      </div>)}
    </div>
  </div>
}

function Ranking({ spec }: { spec: ChartSpec }) {
  const s=spec.series[0]
  const points=spec.points.map(point=>({...point,value:numeric(point[s.key])})).filter(point=>point.value!==null)
  const max=Math.max(0,...points.map(point=>Math.abs(point.value!)))
  const signed=points.some(point=>point.value!<0)
  if(!points.length) return <EmptyChart/>
  return <div className="space-y-4 py-1">
    {points.map((point,index)=>{
      const width=max===0?0:Math.abs(point.value!)/max*100
      const color=point.value!<0 ? "#d97706" : s.color??"hsl(var(--primary))"
      return <div key={`${point.label}-${index}`} className="space-y-1.5">
        <div className="flex items-start justify-between gap-4 text-sm"><span className="min-w-0 break-words font-medium" title={point.label}>{point.label}</span><span className="shrink-0 font-semibold tabular-nums">{formatReportValue(point.value,spec.unit)}</span></div>
        {signed?<div className="relative grid h-3 grid-cols-2 rounded-full bg-muted" aria-hidden="true"><div className="flex justify-end border-r border-muted-foreground/50"><i className="block rounded-l-full" style={{width:point.value!<0?`${width}%`:0,background:color}}/></div><div><i className="block h-full rounded-r-full" style={{width:point.value!>=0?`${width}%`:0,background:color}}/></div></div>:<div className="h-2.5 overflow-hidden rounded-full bg-muted" aria-hidden="true"><div className="h-full rounded-full" style={{width:`${width}%`,background:color}} /></div>}
      </div>
    })}
    {signed&&<p className="text-xs text-muted-foreground">Zero baseline at the center; negative values extend left.</p>}
  </div>
}

export function ReportChart({ spec }: { spec: ChartSpec }) {
  const [type,setType]=useState<"line"|"bar">(spec.kind==="line"?"line":"bar")
  const canSwitch=spec.kind==="line"
  return <section className="min-w-0 rounded-2xl border border-border bg-card p-4 sm:p-5">
    <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0 flex-1"><h3 className="font-semibold text-card-foreground">{spec.title}</h3>{spec.description&&<p className="mt-1 text-xs leading-relaxed text-muted-foreground">{spec.description}</p>}</div>
      {canSwitch&&<div className="flex shrink-0 rounded-lg border border-border bg-muted p-0.5" aria-label="Chart style">{(["line","bar"] as const).map(style=><button key={style} type="button" aria-pressed={type===style} onClick={()=>setType(style)} className={cn("rounded-md px-2.5 py-1 text-xs font-medium capitalize",type===style?"bg-card text-foreground shadow-sm":"text-muted-foreground")}>{style}</button>)}</div>}
    </div>
    {spec.kind==="donut"?<Donut spec={spec}/>:spec.kind==="ranking"?<Ranking spec={spec}/>:<Suspense fallback={<div role="status" aria-label="Loading chart" className="flex min-h-[258px] items-center justify-center text-sm text-muted-foreground">Loading chart…</div>}><CartesianReport spec={canSwitch?{...spec,kind:type}:spec}/></Suspense>}
    {spec.note&&<p className="mt-3 border-t border-border pt-3 text-xs leading-relaxed text-muted-foreground">{spec.note}</p>}
  </section>
}

function compare(a:unknown,b:unknown,column:Column) {
  if(a===null||a===undefined) return b===null||b===undefined?0:1
  if(b===null||b===undefined) return -1
  if(["number","amount","percent"].includes(column.kind??"")) {
    const x=numeric(a),y=numeric(b)
    if(x===null) return y===null?0:1
    if(y===null) return -1
    return x-y
  }
  return String(a).localeCompare(String(b),undefined,{numeric:true,sensitivity:"base"})
}

export function ReportDetailsTable({ spec }: { spec: TableSpec }) {
  const [search,setSearch]=useState("")
  const [sort,setSort]=useState<{key:string;direction:"asc"|"desc"}|null>(null)
  const [page,setPage]=useState(0)
  const [pageSize,setPageSize]=useState(10)
  const visible=useMemo(()=>{
    const term=search.trim().toLocaleLowerCase()
    const rows=term?spec.rows.filter(row=>spec.columns.some(c=>formatReportValue(row[c.key],c.kind).toLocaleLowerCase().includes(term)||String(row[c.key]??"").toLocaleLowerCase().includes(term))):spec.rows
    const column=sort&&spec.columns.find(c=>c.key===sort.key)
    return column&&sort?[...rows].sort((a,b)=>compare(a[column.key],b[column.key],column)*(sort.direction==="asc"?1:-1)):rows
  },[spec,search,sort])
  const pages=Math.max(1,Math.ceil(visible.length/pageSize)), current=Math.min(page,pages-1)
  return <section className="min-w-0 rounded-2xl border border-border bg-card">
    <header className="flex flex-wrap items-center justify-between gap-3 p-4 sm:p-5">
      <div><h3 className="font-semibold">{spec.title}</h3><p className="mt-1 text-xs text-muted-foreground">{formatReportValue(spec.rows.length,"number")} records</p></div>
      <div className="relative w-full sm:w-[230px]"><Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"/><Input aria-label={`Search ${spec.title}`} placeholder="Search rows…" className="h-9 pl-9 text-sm" value={search} onChange={event=>{setSearch(event.target.value);setPage(0)}}/></div>
    </header>
    <div className="max-w-full overflow-x-auto">
      <table aria-label={spec.title} className="w-full min-w-[540px] text-sm">
        <thead className="bg-muted text-muted-foreground"><tr>{spec.columns.map(c=>{
          const num=["number","amount","percent"].includes(c.kind??"")
          const active=sort?.key===c.key
          return <th key={c.key} scope="col" aria-sort={active?(sort.direction==="asc"?"ascending":"descending"):"none"} className={cn("whitespace-nowrap px-4 py-3 text-left text-xs font-semibold",num&&"text-right")}>
            <button type="button" className={cn("inline-flex items-center gap-1 text-left hover:text-foreground",num&&"justify-end")} onClick={()=>{setPage(0);setSort({key:c.key,direction:active&&sort.direction==="asc"?"desc":"asc"})}}>
              {c.label}{active?(sort.direction==="asc"?<ArrowUp className="h-3 w-3"/>:<ArrowDown className="h-3 w-3"/>):<ChevronsUpDown className="h-3 w-3 opacity-50"/>}
            </button></th>})}</tr></thead>
        <tbody className="divide-y divide-border">{visible.slice(current*pageSize,(current+1)*pageSize).map((row,index)=><tr key={index} className="odd:bg-card even:bg-muted/30 hover:bg-primary/5">{spec.columns.map(c=>{
          const value=row[c.key], isNum=["number","amount","percent"].includes(c.kind??"")
          return <td key={c.key} className={cn("px-4 py-3 align-middle text-card-foreground",isNum&&"whitespace-nowrap text-right tabular-nums font-medium",isNum&&(numeric(value)??0)<0&&"text-destructive")}>
            {c.kind==="status"?<span className="inline-flex rounded-full border border-border bg-muted px-2 py-1 text-xs">{formatReportValue(value,c.kind)}</span>
            :c.key==="is_low_stock"&&typeof value==="boolean"?<span className={cn("whitespace-nowrap rounded-full px-2 py-1 text-xs font-medium",value?"bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200":"bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200")}>{value?"At risk":"Not flagged"}</span>
            :<span className="break-words">{formatReportValue(value,c.kind)}</span>}
          </td>})}</tr>)}
          {!visible.length&&<tr><td colSpan={spec.columns.length} className="px-4 py-12 text-center text-sm text-muted-foreground">{search?"No rows match your search.":"No records for this report."}</td></tr>}
        </tbody>
      </table>
    </div>
    <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-border p-3 sm:px-5">
      <p className="text-xs text-muted-foreground">{visible.length?current*pageSize+1:0}–{Math.min(visible.length,(current+1)*pageSize)} of {visible.length}{visible.length!==spec.rows.length?` matching (${spec.rows.length} total)`:""}</p>
      <div className="flex items-center gap-2">
        <label className="flex items-center gap-1 text-xs text-muted-foreground">Rows
          <select aria-label={`Rows per page for ${spec.title}`} value={pageSize} onChange={event=>{setPageSize(Number(event.target.value));setPage(0)}} className="rounded-md border border-border bg-card p-1.5 text-foreground">{[10,25,50].map(n=><option key={n}>{n}</option>)}</select>
        </label>
        <Button variant="outline" size="icon" className="h-8 w-8" aria-label="Previous page" disabled={current===0} onClick={()=>setPage(current-1)}><ChevronLeft/></Button>
        <span className="whitespace-nowrap text-xs tabular-nums">{current+1} / {pages}</span>
        <Button variant="outline" size="icon" className="h-8 w-8" aria-label="Next page" disabled={current>=pages-1} onClick={()=>setPage(current+1)}><ChevronRight/></Button>
      </div>
    </footer>
  </section>
}
