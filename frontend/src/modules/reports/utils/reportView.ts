/** Explicit view models for the existing API contracts. Unknown fields and
 * missing numeric values are never silently converted to zeros. */
export type Row = Record<string, unknown>
export type FieldKind = "text" | "number" | "amount" | "percent" | "status" | "date" | "boolean"
export type Column = { key: string; label: string; kind?: FieldKind }
export type Metric = { label: string; value: unknown; kind?: FieldKind; detail?: string; tone?: "positive" | "warning" | "negative" }
export type ChartSeries = { key: string; label: string; color?: string }
export type ChartPoint = { label: string; [key: string]: string | number | null }
export type ChartSpec = {
  title: string; description?: string; kind: "donut" | "bar" | "line" | "ranking"
  points: ChartPoint[]; series: ChartSeries[]; unit?: FieldKind; note?: string
}
export type TableSpec = { title: string; columns: Column[]; rows: Row[] }
export type ReportView = { metrics: Metric[]; charts: ChartSpec[]; tables: TableSpec[]; note?: string; empty?: boolean }

export const numeric = (value: unknown): number | null => {
  if (typeof value !== "number" && (typeof value !== "string" || value.trim() === "")) return null
  const result = Number(value)
  return Number.isFinite(result) ? result : null
}
const object = (value: unknown): Row => value && typeof value === "object" && !Array.isArray(value) ? value as Row : {}
const list = (value: unknown): Row[] => Array.isArray(value) ? value.filter(item => item && typeof item === "object" && !Array.isArray(item)) : []
const section = (data: Row, key: string) => list(data[key])
const hasList = (data: Row, key: string) => Array.isArray(data[key])
const n = (value: unknown) => numeric(value)
const sum = (rows: Row[], key: string): number | null => {
  const numbers = rows.map(row => n(row[key]))
  if (numbers.some(value => value === null)) return null
  return numbers.reduce<number>((total, value) => total + (value ?? 0), 0)
}
const rate = (part: unknown, total: unknown): number | null => {
  const a = n(part), b = n(total)
  return a !== null && b !== null && b > 0 ? a / b * 100 : null
}
export const humanize = (value: unknown): string => {
  if (value === null || value === undefined || value === "") return "—"
  const text = String(value)
  return text.replace(/_/g, " ").toLowerCase().replace(/\b\w/g, char => char.toUpperCase())
}
const dateFormatter = new Intl.DateTimeFormat("en-IN", { month:"short",day:"numeric",year:"numeric",timeZone:"UTC" })
const monthFormatter = new Intl.DateTimeFormat("en-IN", { month:"short",year:"numeric",timeZone:"UTC" })
const numberFormatters = {
  number: new Intl.NumberFormat("en-IN", { maximumFractionDigits:4 }),
  amount: new Intl.NumberFormat("en-IN", { minimumFractionDigits:2, maximumFractionDigits:2 }),
  percent: new Intl.NumberFormat("en-IN", { maximumFractionDigits:2 }),
  compact: new Intl.NumberFormat("en-IN", { notation:"compact",maximumFractionDigits:1 }),
}
export function formatReportValue(value: unknown, kind: FieldKind = "text", compact = false): string {
  if (value === null || value === undefined || value === "") return "—"
  if (kind === "status") return humanize(value)
  if (kind === "boolean") return value === true ? "Yes" : value === false ? "No" : "—"
  if (kind === "date") {
    const text = String(value)
    // Avoid shifting a date-only value across time zones.
    if (/^\d{4}-\d{2}(-\d{2})?/.test(text)) {
      const date = new Date(text.slice(0, 10).length === 7 ? text + "-01T00:00:00Z" : text.slice(0, 10) + "T00:00:00Z")
      if (!Number.isNaN(date.getTime())) return (text.length===7?monthFormatter:dateFormatter).format(date)
    }
    return text
  }
  if (kind==="number"||kind==="amount"||kind==="percent") {
    const valueNumber = numeric(value)
    if (valueNumber === null) return "—"
    const formatted = numberFormatters[compact?"compact":kind].format(valueNumber)
    return formatted + (kind === "percent" ? "%" : "")
  }
  return typeof value === "object" ? JSON.stringify(value) : String(value)
}
const col = (key: string, label: string, kind: FieldKind = "text"): Column => ({ key, label, kind })
const metric = (label: string, value: unknown, kind: FieldKind = "number", detail?: string, tone?: Metric["tone"]): Metric => ({ label, value, kind, detail, tone })
const table = (title: string, rows: Row[], columns: Column[]): TableSpec => ({ title, rows, columns })
const series = (key: string, label: string, color?: string): ChartSeries => ({ key, label, color })
const name = (value: unknown) => value === null || value === undefined || value === "" ? "Not specified" : String(value)
const points = (rows: Row[], label: string, keys: string[], labelKind: FieldKind = "text"): ChartPoint[] =>
  rows.map(row => ({ label: labelKind === "text" ? name(row[label]) : formatReportValue(row[label], labelKind), ...Object.fromEntries(keys.map(key => [key, n(row[key])])) }))
const chart = (title: string, kind: ChartSpec["kind"], rows: ChartPoint[], seriesList: ChartSeries[], unit: FieldKind = "number", description?: string, note?: string): ChartSpec =>
  ({ title, kind, points: rows, series: seriesList, unit, description, note })
const countSeries = [series("count", "Count")]
const orderCols = [col("status", "Status", "status"), col("count", "Orders", "number"), col("total_value", "Order value", "amount")]
const amountCols = [col("code", "Account code"), col("name", "Account"), col("amount", "Amount", "amount")]
const ageCols = [
  col("current_amount", "Not yet due", "amount"), col("overdue_1_30", "1–30 days", "amount"),
  col("overdue_31_60", "31–60 days", "amount"), col("overdue_61_90", "61–90 days", "amount"),
  col("overdue_90_plus", "90+ days", "amount")
]
const AMOUNT_NOTE = "Amounts follow the source report. The reporting API does not specify a currency."
const QUANTITY_NOTE = "Quantities are shown as reported. Different products or materials may use different units."
const numericRow = (label: string, key: string, value: unknown): ChartPoint => ({ label, [key]: n(value) })
const byDate = (rows: Row[], key: string) => [...rows].sort((a, b) => name(a[key]).localeCompare(name(b[key])))
const top = (rows: Row[], key: string, limit = 8) => [...rows].filter(row => n(row[key]) !== null).sort((a, b) => (n(b[key]) ?? 0) - (n(a[key]) ?? 0)).slice(0, limit)

export function buildReportView(id: string, payload: unknown): ReportView | null {
  const data = object(payload)
  const rows = list(payload)
  switch (id) {
    case "inventory-summary": {
      if (!Array.isArray(payload)) return null
      const low = rows.filter(row => row.is_low_stock === true)
      const known = rows.filter(row => typeof row.is_low_stock === "boolean")
      const counts = new Map<string, number>()
      low.forEach(row => counts.set(name(row.category), (counts.get(name(row.category)) ?? 0) + 1))
      return { metrics: [metric("Materials tracked", rows.length), metric("Below reorder level", low.length, "number", "Materials at or below reorder level", low.length ? "warning" : "positive"), metric("Above reorder level", known.length - low.length), metric("Reorder risk", rate(low.length, known.length), "percent", "Share of materials with a stock flag")],
        charts: [chart("Stock availability", "donut", [numericRow("At reorder risk", "count", low.length), numericRow("Not flagged", "count", known.length - low.length), ...(known.length < rows.length ? [numericRow("Unknown", "count", rows.length - known.length)] : [])], countSeries, "number", "Material count by reorder flag"), chart("Reorder risks by category", "ranking", [...counts].sort((a,b) => b[1]-a[1]).slice(0,8).map(([label,count]) => ({ label, count })), countSeries, "number", "Up to 8 categories with low-stock materials")],
        tables: [table("Material stock position", rows, [col("code","Code"), col("name","Material"), col("category","Category"), col("uom","UOM"), col("quantity_on_hand","On hand","number"), col("quantity_reserved","Reserved","number"), col("available","Available","number"), col("reorder_level","Reorder level","number"), col("is_low_stock","Reorder risk","boolean")])], empty: rows.length === 0 }
    }
    case "near-empty-batches": {
      if (!Array.isArray(payload)) return null
      const lowest = [...rows].filter(row => n(row.percent_remaining) !== null).sort((a,b) => n(a.percent_remaining)! - n(b.percent_remaining)!).slice(0,8)
      return { metrics: [metric("Batches at threshold", rows.length, "number", "Matching the selected remaining-stock limit", rows.length ? "warning" : "positive"), metric("Fully depleted", rows.filter(row => n(row.remaining_quantity) === 0).length), metric("Lowest remaining", lowest[0]?.percent_remaining, "percent")],
        charts: [chart("Batches with least stock remaining", "ranking", points(lowest, "batch_number", ["percent_remaining"]), [series("percent_remaining","Remaining", "#d97706")], "percent", "Lowest 8 matching batches")],
        tables: [table("Batch stock", rows, [col("batch_number","Batch"), col("material_id","Material ID"), col("original_quantity","Original quantity","number"), col("remaining_quantity","Remaining quantity","number"), col("percent_remaining","Remaining","percent")])], empty: !rows.length, note: QUANTITY_NOTE }
    }
    case "inventory-turnover": {
      if (!Array.isArray(payload)) return null
      const buckets = new Map<number,number>()
      rows.forEach(row => { const months = n(row.months_count); if (months !== null) buckets.set(months, (buckets.get(months) ?? 0) + 1) })
      return { metrics: [metric("Materials with records", rows.length), metric("Materials with consumption", rows.filter(row => (n(row.total_consumed) ?? 0) > 0).length), metric("Longest recorded history", buckets.size ? Math.max(...buckets.keys()) : null, "number", "Months in reporting view")],
        charts: [chart("Consumption history coverage","bar",[...buckets].sort((a,b) => a[0]-b[0]).map(([months,count]) => ({label:`${months} mo`,count})),[series("count","Materials")],"number","Number of materials by months of recorded consumption")],
        tables: [table("Material consumption", rows,[col("code","Code"),col("name","Material"),col("total_consumed","Total consumed","number"),col("months_count","Months","number"),col("avg_monthly_consumption","Avg monthly consumption","number")])], empty: !rows.length, note: "Consumption is shown per material; this source does not provide stock valuations or a true turnover ratio. " + QUANTITY_NOTE }
    }
    case "production-summary": {
      if (!hasList(data,"by_status")) return null
      const status = section(data,"by_status")
      return {metrics:[metric("Work orders",sum(status,"count")),metric("Average cycle time",data.cycle_time_hours,"number","Hours across completed samples"),metric("QC pass rate",data.qc_pass_rate_percent,"percent","Reported QC rate; no inspection count in this source"),metric("Rework count",data.rework_count,"number","Last 30 days")],
        charts:[chart("Work order status","donut",points(status,"status",["count"],"status"),countSeries),chart("Production and scrap by status","bar",points(status,"status",["total_produced","total_scrap"],"status"),[series("total_produced","Produced"),series("total_scrap","Scrap","#dc2626")],"number",undefined, QUANTITY_NOTE)],
        tables:[table("Work order status details",status,[col("status","Status","status"),col("count","Work orders","number"),col("total_produced","Produced","number"),col("total_scrap","Scrap","number")])],empty:status.length===0}
    }
    case "manufacturing-kpis": {
      if (!("oee" in data) || !("total_produced" in data)) return null
      const produced = n(data.total_produced), completed = n(data.total_completed)
      const hasProduction = produced !== null && produced > 0, hasCompleted = completed !== null && completed > 0
      const kpis=[metric("Estimated OEE",hasCompleted || hasProduction ? data.oee : null,"percent","Estimated overall equipment effectiveness"),metric("Yield rate",hasProduction?data.yield_rate:null,"percent","Good output / produced quantity"),metric("Scrap rate",hasProduction?data.scrap_rate:null,"percent","Scrapped / produced quantity"),metric("Rework rate",hasCompleted?data.rework_rate:null,"percent","Rework / completed work orders"),metric("Estimated inventory turnover",data.inventory_turnover,"number","Turns per selected period"),metric("Completed work orders",data.total_completed)]
      const kpiRows=kpis.map(kpi=>({metric:kpi.label,value:kpi.value,measurement:kpi.kind==="percent"?"%":kpi.label.includes("turnover")?"Turns":"Orders",definition:kpi.detail??"Completed work orders"}))
      const percentages=kpis.slice(0,4).map(kpi=>numericRow(kpi.label,"value",kpi.value))
      return {metrics:kpis,charts:[chart("Manufacturing performance","ranking",percentages,[series("value","Rate")],"percent","Independent measures; rates are not parts of one total"),chart("Recorded production quantity","bar",[ {label:"Selected period",produced:produced,scrap:n(data.total_scrap)} ],[series("produced","Produced"),series("scrap","Scrap","#dc2626")],"number",undefined,QUANTITY_NOTE)],tables:[table("KPI definitions & values",kpiRows,[col("metric","Metric"),col("value","Value","number"),col("measurement","Unit"),col("definition","Definition")]),table("Underlying counts",[{produced:data.total_produced,scrap:data.total_scrap,completed:data.total_completed,rework:data.total_rework}],[col("produced","Quantity produced","number"),col("scrap","Quantity scrapped","number"),col("completed","Completed work orders","number"),col("rework","Rework count","number")])],empty:produced===0 && completed===0,note:"OEE and inventory turnover are estimates from the existing API, not equipment sensor measurements or independently audited targets."}
    }
    case "production-efficiency": {
      if (!Array.isArray(payload)) return null
      const monthly=byDate(rows,"month"), latest=monthly[monthly.length-1]
      return {metrics:[metric("Reported months",rows.length),metric("Latest scrap rate",latest?.scrap_percentage,"percent",latest?formatReportValue(latest.month,"date"):undefined),metric("Produced quantity",sum(rows,"total_produced")),metric("Scrap quantity",sum(rows,"total_scrap"))],
        charts:[chart("Monthly scrap rate","line",points(monthly,"month",["scrap_percentage"],"date"),[series("scrap_percentage","Scrap rate","#dc2626")],"percent","Actual values for reported months"),chart("Production quantities","bar",points(monthly,"month",["total_produced","total_scrap"],"date"),[series("total_produced","Produced"),series("total_scrap","Scrap","#dc2626")],"number",undefined,QUANTITY_NOTE)],
        tables:[table("Monthly efficiency",monthly,[col("month","Month","date"),col("total_produced","Produced","number"),col("total_scrap","Scrap","number"),col("scrap_percentage","Scrap rate","percent")])],empty:!rows.length}
    }
    case "sales-summary":
    case "procurement-summary": {
      if (!hasList(data,"by_status")) return null
      const status=section(data,"by_status"), sales=id==="sales-summary", monthly=byDate(section(data,"monthly"),"month")
      const count=sum(status,"count"), value=sum(status,"total_value"), monthlyValue=sales&&hasList(data,"monthly")?sum(monthly,"revenue"):null
      const metrics=[metric(sales?"Sales orders":"Purchase orders",count),metric("Total order value",value,"amount"),metric("Order statuses",status.length)]
      if(sales) metrics.push(metric("Recent order value",monthlyValue,"amount","Last 6 months by order creation date"))
      const charts=[chart("Order status","donut",points(status,"status",["count"],"status"),countSeries,"number","Order count by status")]
      if(sales) charts.unshift(chart("Monthly sales order value","line",points(monthly,"month",["revenue"],"date"),[series("revenue","Order value")],"amount","Last 6 months; order value rather than recognized revenue"))
      charts.push(chart("Order value by status","bar",points(status,"status",["total_value"],"status"),[series("total_value","Order value")],"amount"))
      const tables=[table(sales?"Sales orders by status":"Purchase orders by status",status,orderCols)]
      if(sales) tables.push(table("Monthly sales orders",monthly,[col("month","Month","date"),col("orders","Orders","number"),col("revenue","Order value","amount")]))
      return {metrics,charts,tables,empty:!status.length&&!monthly.length,note:"Includes all statuses returned by the order report; not a recognized revenue or paid-invoice statement. "+AMOUNT_NOTE}
    }
    case "top-clients": {
      if (!Array.isArray(payload)) return null
      const ranked=top(rows,"total_revenue",10)
      return { metrics:[metric("Clients returned",rows.length),metric("Sales orders",sum(rows,"order_count")),metric("Highest order value",ranked[0]?.total_revenue,"amount",ranked[0]?name(ranked[0].name):undefined)],
        charts:[chart("Customer order value ranking","ranking",points(ranked,"name",["total_revenue"]),[series("total_revenue","Order value")],"amount","Ranked by recorded order value; customers with no value are listed in the table")],
        tables:[table("Top clients",rows,[col("code","Code"),col("name","Client"),col("order_count","Orders","number"),col("total_revenue","Order value","amount")])],empty:!rows.length,note:AMOUNT_NOTE }
    }
    case "quality-summary": {
      if (!hasList(data,"by_result")) return null
      const result=section(data,"by_result")
      return {metrics:[metric("Inspections",sum(result,"count")),metric("Result categories",result.length)],charts:[chart("Inspection result mix","donut",points(result,"result",["count"],"status"),countSeries),chart("Inspections by result","bar",points(result,"result",["count"],"status"),countSeries)],tables:[table("Inspection results",result,[col("result","Result","status"),col("count","Inspections","number")])],empty:!result.length}
    }
    case "cycle-time": {
      if(!hasList(data,"entries")) return null
      const records=section(data,"entries"), samples=sum(records,"sample_count")
      return {metrics:[metric("Products measured",records.length),metric("Completed samples",samples),metric("Longest average cycle",top(records,"avg_cycle_time_hours",1)[0]?.avg_cycle_time_hours,"number","Hours; product-level average")],
        charts:[chart("Average cycle time by product","ranking",points(top(records,"avg_cycle_time_hours"),"product_name",["avg_cycle_time_hours"]),[series("avg_cycle_time_hours","Average hours")],"number","8 longest product averages; hours")],
        tables:[table("Cycle time by product",records,[col("product_name","Product"),col("avg_cycle_time_hours","Average hours","number"),col("min_cycle_time_hours","Minimum hours","number"),col("max_cycle_time_hours","Maximum hours","number"),col("sample_count","Completed samples","number")])],empty:!records.length}
    }
    case "qc-rate": {
      if(!hasList(data,"entries")) return null
      const records=section(data,"entries"), inspections=sum(records,"total_inspections")
      return {metrics:[metric("Total inspections",inspections),metric("Passed",sum(records,"passed")),metric("Failed",sum(records,"failed"),"number",undefined,"warning"),metric("Overall pass rate",inspections&&inspections>0?data.overall_pass_rate:null,"percent")],
        charts:[chart("Pass / fail by product","bar",points(top(records,"total_inspections"),"product_name",["passed","failed"]),[series("passed","Passed","#16a34a"),series("failed","Failed","#dc2626")],"number","8 products with most inspections")],
        tables:[table("QC by product",records,[col("product_name","Product"),col("total_inspections","Inspections","number"),col("passed","Passed","number"),col("failed","Failed","number"),col("pass_rate","Pass rate","percent")])],empty:!records.length}
    }
    case "output": {
      if(!hasList(data,"entries")) return null
      const records=byDate(section(data,"entries"),"period_start"), planned=sum(records,"total_planned"), actual=sum(records,"total_produced")
      return {metrics:[metric("Planned quantity",planned),metric("Produced quantity",actual),metric("Achievement rate",rate(actual,planned),"percent"),metric("Scrap quantity",sum(records,"total_scrap"))],
        charts:[chart("Planned vs actual output","bar",points(records,"period_start",["total_planned","total_produced"],"date"),[series("total_planned","Planned","#94a3b8"),series("total_produced","Produced")],"number","Comparison by selected aggregation",QUANTITY_NOTE),chart("Plan achievement","line",points(records.map(row=>({...row,achievement_rate:(n(row.total_planned)??0)>0?row.achievement_rate:null})),"period_start",["achievement_rate"],"date"),[series("achievement_rate","Achievement")],"percent",undefined,"Periods without positive planned quantity have no meaningful achievement rate.")],
        tables:[table("Production output by period",records.map(row=>({...row,achievement_rate:(n(row.total_planned)??0)>0?row.achievement_rate:null})),[col("period_start","Period","date"),col("total_planned","Planned","number"),col("total_produced","Produced","number"),col("total_scrap","Scrap","number"),col("work_order_count","Work orders","number"),col("achievement_rate","Achievement","percent")])],empty:!records.length,note:QUANTITY_NOTE}
    }
    case "material-variance": {
      if(!hasList(data,"entries")) return null
      const records=section(data,"entries"), ranked=[...records].filter(row=>n(row.variance_percentage)!==null&& (n(row.total_planned)??0)>0).sort((a,b)=>Math.abs(n(b.variance_percentage)!) - Math.abs(n(a.variance_percentage)!)).slice(0,8)
      return {metrics:[metric("Materials measured",records.length),metric("Over-consumed",records.filter(row=>(n(row.total_variance)??0)>0).length,"number",undefined,"warning"),metric("Under-consumed",records.filter(row=>(n(row.total_variance)??0)<0).length),metric("On plan",records.filter(row=>n(row.total_variance)===0).length)],
        charts:[chart("Largest relative material variances","ranking",points(ranked,"material_name",["variance_percentage"]),[series("variance_percentage","Variance %")],"percent","Largest absolute deviations; positive = over-consumed","Percentage comparison excludes zero planned quantities.")],
        tables:[table("Material variance",records.map(row=>({...row,variance_percentage:(n(row.total_planned)??0)>0?row.variance_percentage:null})),[col("material_code","Code"),col("material_name","Material"),col("total_planned","Planned quantity","number"),col("total_actual","Actual quantity","number"),col("total_variance","Variance quantity","number"),col("variance_percentage","Variance","percent"),col("work_order_count","Work orders","number")])],empty:!records.length,note:QUANTITY_NOTE}
    }
    case "sales-fulfillment": {
      if(!hasList(data,"entries")) return null
      const records=section(data,"entries"), total=sum(records,"total_orders"), fulfilled=sum(records,"fulfilled_orders")
      return {metrics:[metric("Sales orders",total),metric("Fulfilled orders",fulfilled),metric("Fulfillment rate",rate(fulfilled,total),"percent"),metric("Customers",records.length)],
        charts:[chart("Fulfilled vs total orders","bar",points(top(records,"total_orders"),"client_name",["total_orders","fulfilled_orders"]),[series("total_orders","Total orders","#94a3b8"),series("fulfilled_orders","Fulfilled","#16a34a")],"number","8 customers with most orders"),chart("Longest average fulfillment time","ranking",points(top(records,"avg_fulfillment_hours"),"client_name",["avg_fulfillment_hours"]),[series("avg_fulfillment_hours","Hours")],"number","Customers with recorded delivery timing")],
        tables:[table("Customer fulfillment",records,[col("client_name","Customer"),col("total_orders","Orders","number"),col("fulfilled_orders","Fulfilled","number"),col("fulfillment_rate","Fulfillment rate","percent"),col("avg_fulfillment_hours","Average hours","number"),col("avg_fulfillment_days","Average days","number")])],empty:!records.length,note:typeof data.timing_basis==="string"?data.timing_basis:"Timing is measured from order creation to last recorded delivery."}
    }
    case "finance-summary": {
      const ar=object(data.ar),ap=object(data.ap),pnl=object(data.profit_and_loss),cash=object(data.cash_flow)
      if(!("total_billed" in ar) || !("total_payable" in ap)) return null
      const pairs=[{label:"Receivables",total:n(ar.total_billed),settled:n(ar.total_collected),outstanding:n(ar.total_outstanding)},{label:"Payables",total:n(ap.total_payable),settled:n(ap.total_paid),outstanding:n(ap.outstanding)}]
      return {metrics:[metric("Receivables outstanding",ar.total_outstanding,"amount"),metric("Payables outstanding",ap.outstanding,"amount"),metric("Net profit / loss",pnl.net_profit,"amount","Posted accounting entries",(n(pnl.net_profit)??0)<0?"negative":undefined),metric("Net cash flow",cash.net_cash_flow,"amount","Last 6 months")],
        charts:[chart("Receivables & payables","bar",pairs,[series("total","Total"),series("settled","Settled","#16a34a"),series("outstanding","Outstanding","#d97706")],"amount","Invoice totals, paid amounts and outstanding balances"),chart("Profit & loss position","bar",[numericRow("Income","value",pnl.income),numericRow("Expenses","value",pnl.expense),numericRow("Net profit / loss","value",pnl.net_profit)],[series("value","Amount")],"amount","Accounting totals")],
        tables:[table("Receivables and payables",pairs.map((row,index)=>({...row,open_count:index===0?ar.open_count:ap.open_count})),[col("label","Type"),col("total","Total","amount"),col("settled","Settled","amount"),col("outstanding","Outstanding","amount"),col("open_count","Open invoices","number")]),table("Profit and cash totals",[{label:"Income",amount:pnl.income},{label:"Expense",amount:pnl.expense},{label:"Net profit / loss",amount:pnl.net_profit},{label:"Cash in (6 months)",amount:cash.cash_in},{label:"Cash out (6 months)",amount:cash.cash_out},{label:"Net cash flow (6 months)",amount:cash.net_cash_flow}],[col("label","Metric"),col("amount","Amount","amount")])],note:AMOUNT_NOTE}
    }
    case "finance-ar-aging":
    case "finance-ap-aging": {
      if(!Array.isArray(payload)) return null
      const ar=id==="finance-ar-aging", labelKey=ar?"client_name":"supplier_name"
      const buckets=ageCols.map(c=>numericRow(c.label,"amount",sum(rows,c.key)))
      const outstanding=sum(rows,"total_outstanding"),notDue=sum(rows,"current_amount")
      const overdue=outstanding!==null&&notDue!==null?outstanding-notDue:null
      return {metrics:[metric("Total outstanding",outstanding,"amount"),metric("Not yet due",notDue,"amount"),metric("Overdue",overdue,"amount",undefined,"warning"),metric("90+ days overdue",sum(rows,"overdue_90_plus"),"amount",undefined,"negative")],
        charts:[chart("Aging by due date","bar",buckets,[series("amount","Outstanding","#d97706")],"amount","Amount grouped by days past invoice due date"),chart(ar?"Largest customer balances":"Largest supplier balances","ranking",points(top(rows,"total_outstanding"),labelKey,["total_outstanding"]),[series("total_outstanding","Outstanding")],"amount","8 largest outstanding balances")],
        tables:[table(ar?"Customer aging":"Supplier aging",rows,[col(labelKey,ar?"Customer":"Supplier"),...ageCols,col("total_outstanding","Total outstanding","amount")])],empty:!rows.length,note:AMOUNT_NOTE}
    }
    case "finance-trial-balance": {
      if(!hasList(data,"items")) return null
      const records=section(data,"items"),totals=object(data.totals)
      return {metrics:[metric("Total debit",totals.debit,"amount"),metric("Total credit",totals.credit,"amount"),metric("Reconciliation",totals.is_balanced===true?"Balanced":totals.is_balanced===false?"Unbalanced":null,"text","Backend reconciliation result",totals.is_balanced===true?"positive":totals.is_balanced===false?"negative":undefined),metric("Accounts",records.length)],
        charts:[chart("Debit vs credit","bar",[{label:"Posted entries",debit:n(totals.debit),credit:n(totals.credit)}],[series("debit","Debit"),series("credit","Credit","#0d9488")],"amount","Reconciliation totals")],
        tables:[table("Trial balance by account",records,[col("code","Code"),col("name","Account"),col("account_type","Type","status"),col("debit","Debit","amount"),col("credit","Credit","amount"),col("balance","Balance","amount")])],empty:!records.length,note:AMOUNT_NOTE}
    }
    case "finance-profit-loss": {
      if(!hasList(data,"income")||!hasList(data,"expenses")) return null
      const income=section(data,"income"),expenses=section(data,"expenses"),totals=object(data.totals)
      return {metrics:[metric("Total income",totals.income,"amount"),metric("Total expense",totals.expense,"amount"),metric("Net profit / loss",totals.net_profit,"amount",undefined,(n(totals.net_profit)??0)<0?"negative":"positive")],
        charts:[chart("Profit & loss summary","bar",[numericRow("Income","amount",totals.income),numericRow("Expenses","amount",totals.expense),numericRow("Net profit / loss","amount",totals.net_profit)],[series("amount","Amount")],"amount","Posted accounting entries"),chart("Largest expense accounts","ranking",points(top(expenses,"amount"),"name",["amount"]),[series("amount","Expense","#d97706")],"amount","Up to 8 expense accounts by reported amount")],
        tables:[table("Income accounts",income,amountCols),table("Expense accounts",expenses,amountCols)],empty:!income.length&&!expenses.length,note:AMOUNT_NOTE}
    }
    case "finance-balance-sheet": {
      if(!hasList(data,"assets")||!hasList(data,"liabilities")||!hasList(data,"equity")) return null
      const totals=object(data.totals),assets=section(data,"assets"),liabilities=section(data,"liabilities"),equity=section(data,"equity")
      return {metrics:[metric("Total assets",totals.assets,"amount"),metric("Total liabilities",totals.liabilities,"amount"),metric("Total equity",totals.equity,"amount"),metric("Liabilities + equity",totals.liabilities_and_equity,"amount",totals.is_balanced===true?"Balanced":totals.is_balanced===false?"Unbalanced":"Reconciliation unavailable",totals.is_balanced===true?"positive":totals.is_balanced===false?"negative":undefined)],
        charts:[chart("Balance sheet reconciliation","bar",[{label:"Balance sheet",assets:n(totals.assets),liabilities_and_equity:n(totals.liabilities_and_equity)}],[series("assets","Assets"),series("liabilities_and_equity","Liabilities + equity","#0d9488")],"amount"),chart("Liabilities and equity","bar",[numericRow("Liabilities","amount",totals.liabilities),numericRow("Equity","amount",totals.equity)],[series("amount","Amount")],"amount")],
        tables:[table("Assets",assets,amountCols),table("Liabilities",liabilities,amountCols),table("Equity",equity,amountCols)],empty:!assets.length&&!liabilities.length&&!equity.length,note:AMOUNT_NOTE}
    }
    case "finance-cash-flow": {
      if(!hasList(data,"items")) return null
      const records=byDate(section(data,"items"),"month"),totals=object(data.totals)
      return {metrics:[metric("Cash inflow",totals.cash_in,"amount"),metric("Cash outflow",totals.cash_out,"amount"),metric("Net cash flow",totals.net_cash_flow,"amount",undefined,(n(totals.net_cash_flow)??0)<0?"negative":"positive"),metric("Months with records",records.length)],
        charts:[chart("Monthly cash inflow & outflow","bar",points(records,"month",["cash_in","cash_out"],"date"),[series("cash_in","Inflow","#16a34a"),series("cash_out","Outflow","#d97706")],"amount"),chart("Net cash movement","line",records.map(row=>{const a=n(row.cash_in),b=n(row.cash_out);return numericRow(formatReportValue(row.month,"date"),"net",a!==null&&b!==null?a-b:null)}),[series("net","Net movement")],"amount")],
        tables:[table("Monthly cash flow",records,[col("month","Month","date"),col("cash_in","Cash in","amount"),col("cash_out","Cash out","amount")])],empty:!records.length,note:AMOUNT_NOTE}
    }
    default: return null
  }
}

/** Quote text cells, prevent spreadsheet formula evaluation on untrusted names,
 * preserve numeric strings exactly, and include every returned table row. */
function csvCell(value: unknown, kind: FieldKind = "text"): string {
  let text = value === null || value === undefined ? "" : typeof value === "object" ? JSON.stringify(value) : String(value)
  const numericField = ["number","amount","percent"].includes(kind) && numeric(value) !== null
  if (!numericField && /^[\s]*[=+\-@\t\r]/.test(text)) text = "'" + text
  return '"' + text.replace(/"/g, '""') + '"'
}
export function reportCsv(view: ReportView, context?: { report: string; scope: string }): string {
  const lines: string[] = []
  if (context) lines.push(csvCell(context.report), csvCell(context.scope), "")
  if (view.note) lines.push(csvCell(view.note), "")
  lines.push('"Metric","Value","Context"')
  for (const item of view.metrics) lines.push([csvCell(item.label),csvCell(item.value,item.kind),csvCell(item.detail ?? (item.kind==="percent"?"Percent":undefined))].join(","))
  for (const spec of view.tables) {
    lines.push("",csvCell(spec.title),spec.columns.map(c=>csvCell(c.label)).join(","))
    for(const row of spec.rows) lines.push(spec.columns.map(c=>csvCell(row[c.key],c.kind)).join(","))
  }
  return "\uFEFF" + lines.join("\r\n")
}
