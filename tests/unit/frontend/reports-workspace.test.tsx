import React from "react"
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { MemoryRouter, matchRoutes } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { allowedReportModules, reportModules, selectReport } from "@/modules/reports/utils/reportCatalog"
import { apiReportParams, defaultFilters, filtersValid } from "@/modules/reports/utils/reportFilters"
import { buildReportView, formatReportValue, numeric, reportCsv } from "@/modules/reports/utils/reportView"
import { reportsRoutes } from "@/modules/reports/routes"
import ReportsPage from "@/modules/reports/pages/ReportsPage"

const mocks = vi.hoisted(()=>({
  get:vi.fn(),
  permissions:new Set<string>(),
}))
vi.mock("@/services/api-client",()=>({default:{get:mocks.get},apiClient:{get:mocks.get}}))
vi.mock("@/hooks/usePermissions",()=>({usePermissions:()=>({hasPermission:(permission:string)=>mocks.permissions.has(permission)})}))
// The DOM test runner has no layout engine; real chart output is verified with Chromium.
vi.mock("recharts",()=>({
  ResponsiveContainer:({children}:any)=><div data-testid="chart">{children}</div>,
  BarChart:({children}:any)=><div>{children}</div>,LineChart:({children}:any)=><div>{children}</div>,
  Bar:()=>null,Line:()=>null,CartesianGrid:()=>null,Legend:()=>null,ReferenceLine:()=>null,Tooltip:()=>null,XAxis:()=>null,YAxis:()=>null,
}))

const examples:Record<string,unknown>={
  "inventory-summary":[{code:"M01",name:"Steel",category:"Metal",uom:"kg",quantity_on_hand:"12.5",quantity_reserved:2,available:"10.5",reorder_level:11,is_low_stock:true},{code:"M02",name:"Oil",category:"Liquid",uom:"L",quantity_on_hand:40,quantity_reserved:0,available:40,reorder_level:10,is_low_stock:false}],
  "near-empty-batches":[{batch_number:"B-001",material_id:"m1",original_quantity:100,remaining_quantity:5,percent_remaining:5}],
  "inventory-turnover":[{code:"M01",name:"Steel",total_consumed:"100.0",months_count:2,avg_monthly_consumption:"50"}],
  "production-summary":{by_status:[{status:"COMPLETED",count:12,total_produced:100,total_scrap:5}],cycle_time_hours:4,qc_pass_rate_percent:90,rework_count:2},
  "manufacturing-kpis":{oee:80,yield_rate:95,scrap_rate:5,rework_rate:10,inventory_turnover:2,total_produced:100,total_completed:10,total_scrap:5,total_rework:1},
  "production-efficiency":[{month:"2026-01-01",total_produced:100,total_scrap:5,scrap_percentage:5}],
  "cycle-time":{entries:[{product_name:"Pump",avg_cycle_time_hours:7,min_cycle_time_hours:5,max_cycle_time_hours:12,sample_count:3}]},
  "qc-rate":{entries:[{product_name:"Pump",total_inspections:10,passed:9,failed:1,pass_rate:90}],overall_pass_rate:90},
  "output":{entries:[{period_start:"2026-01-01",total_planned:100,total_produced:120,total_scrap:5,work_order_count:1,achievement_rate:120}]},
  "material-variance":{entries:[{material_code:"M01",material_name:"Steel",total_planned:100,total_actual:110,total_variance:10,variance_percentage:10,work_order_count:2},{material_code:"M02",material_name:"Oil",total_planned:10,total_actual:6,total_variance:-4,variance_percentage:-40,work_order_count:1}]},
  "sales-summary":{by_status:[{status:"DELIVERED",count:8,total_value:"40000"},{status:"PENDING",count:2,total_value:"6000"}],monthly:[{month:"2026-01-01",orders:1,revenue:"5000"},{month:"2026-02-01",orders:9,revenue:"41000"}]},
  "sales-fulfillment":{entries:[{client_name:"Client A",total_orders:10,fulfilled_orders:8,fulfillment_rate:80,avg_fulfillment_hours:48,avg_fulfillment_days:2}],timing_basis:"Created to last delivery"},
  "top-clients":[{code:"C1",name:"Client A",order_count:8,total_revenue:"40000"},{code:"C2",name:"=unsafe",order_count:0,total_revenue:null}],
  "procurement-summary":{by_status:[{status:"RECEIVED",count:2,total_value:1234}]},
  "quality-summary":{by_result:[{result:"PASS",count:9},{result:"FAIL",count:1}]},
  "finance-summary":{ar:{total_billed:100,total_collected:60,total_outstanding:40,open_count:1},ap:{total_payable:80,total_paid:50,outstanding:30,open_count:1},profit_and_loss:{income:100,expense:80,net_profit:20},cash_flow:{cash_in:60,cash_out:50,net_cash_flow:10}},
  "finance-ar-aging":[{client_name:"Client A",current_amount:50,overdue_1_30:10,overdue_31_60:20,overdue_61_90:0,overdue_90_plus:20,total_outstanding:100}],
  "finance-ap-aging":[{supplier_name:"Supplier A",current_amount:50,overdue_1_30:10,overdue_31_60:20,overdue_61_90:0,overdue_90_plus:20,total_outstanding:100}],
  "finance-trial-balance":{as_of:"2026-01-01",items:[{code:"001",name:"Bank",account_type:"ASSET",debit:100,credit:60,balance:40}],totals:{debit:100,credit:60,is_balanced:false}},
  "finance-profit-loss":{income:[{code:"001",name:"Sales",amount:120}],expenses:[{code:"002",name:"Rent",amount:150}],totals:{income:120,expense:150,net_profit:-30}},
  "finance-balance-sheet":{assets:[{code:"001",name:"Bank",amount:100}],liabilities:[{code:"002",name:"Loan",amount:50}],equity:[{code:"003",name:"Capital",amount:50}],totals:{assets:100,liabilities:50,equity:50,liabilities_and_equity:100,is_balanced:true}},
  "finance-cash-flow":{items:[{month:"2026-01",cash_in:100,cash_out:150}],totals:{cash_in:100,cash_out:150,net_cash_flow:-50}},
}

beforeEach(()=>{
  mocks.permissions=new Set(reportModules.map(module=>module.permission))
  mocks.get.mockReset()
  mocks.get.mockImplementation(async(path:string)=> {
    const report=reportModules.flatMap(m=>m.reports).find(r=>path===`/reports${r.path}`)
    if(!report) throw new Error("Unexpected API path "+path)
    return {data:examples[report.id]}
  })
})
afterEach(cleanup)

function mount(route="/reports") {
  const client=new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0}}})
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[route]}><ReportsPage/></MemoryRouter></QueryClientProvider>)
}

describe("report center",()=>{
  it("maps every advertised API-backed report to a visual and detailed data view",()=>{
    for(const definition of reportModules.flatMap(module=>module.reports).filter(report=>report.path)) {
      expect(buildReportView(definition.id,examples[definition.id]),definition.id).not.toBeNull()
      expect(buildReportView(definition.id,examples[definition.id])?.tables.length,definition.id).toBeGreaterThan(0)
      expect(buildReportView(definition.id,examples[definition.id])?.charts.length,definition.id).toBeGreaterThan(0)
    }
    expect(buildReportView("sales-summary",{detail:"error"})).toBeNull()
  })
  it("uses real numeric values, leaves missing values unknown and avoids summing mixed stock units",()=>{
    expect(numeric("12.5")).toBe(12.5)
    expect(numeric("")).toBeNull()
    expect(numeric(null)).toBeNull()
    expect(formatReportValue(null,"amount")).toBe("—")
    const stock=buildReportView("inventory-summary",examples["inventory-summary"])!
    expect(stock.metrics.map(m=>m.value)).toEqual([2,1,1,50])
    const sales=buildReportView("sales-summary",examples["sales-summary"])!
    expect(sales.metrics[1].value).toBe(46000)
    expect(buildReportView("output",examples.output)?.metrics[2].value).toBe(120)
    expect(buildReportView("finance-ar-aging",examples["finance-ar-aging"])?.metrics[2].value).toBe(50)
    expect(buildReportView("finance-cash-flow",examples["finance-cash-flow"])?.charts[1].points[0].net).toBe(-50)
    expect(buildReportView("top-clients",examples["top-clients"])?.tables[0].rows[1].total_revenue).toBeNull()
  })
  it("does not present zero-plan ratios as measured rates",()=>{
    const output=buildReportView("output",{entries:[{period_start:"2026-01-01",total_planned:0,total_produced:10,achievement_rate:0}]})!
    expect(output.metrics[2].value).toBeNull()
    expect(output.charts[1].points[0].achievement_rate).toBeNull()
    expect(output.tables[0].rows[0].achievement_rate).toBeNull()
    const variance=buildReportView("material-variance",{entries:[{material_name:"Steel",total_planned:0,total_actual:10,total_variance:10,variance_percentage:0}]})!
    expect(variance.charts[0].points).toEqual([])
    expect(variance.tables[0].rows[0].variance_percentage).toBeNull()
  })
  it("defends CSV export from formula injection and preserves negative numbers",()=>{
    const csv=reportCsv(buildReportView("top-clients",examples["top-clients"])!)
    expect(csv).toContain("'=unsafe")
    expect(csv).toContain('"40000"')
    expect(reportCsv(buildReportView("finance-profit-loss",examples["finance-profit-loss"])!)).toContain('"-30"')
    expect(reportCsv(buildReportView("finance-profit-loss",examples["finance-profit-loss"])!)).not.toContain("'-30")
  })
  it("uses the supported API parameter names only and rejects invalid ranges",()=>{
    const params=defaultFilters("range",new URLSearchParams("date_from=2026-01-01&date_to=2026-01-31"))
    expect(apiReportParams("range",params)).toEqual({date_from:"2026-01-01",date_to:"2026-01-31"})
    expect(apiReportParams("profit-range",params)).toEqual({from_date:"2026-01-01",to_date:"2026-01-31"})
    expect(apiReportParams("none",params)).toEqual({})
    expect(apiReportParams("threshold",{...params,threshold:"5"})).toEqual({threshold_pct:5})
    expect(filtersValid("range",{...params,from:"2026-02-01"})).toBe(false)
  })
  it("matches all four formerly missing deep links and original KPI route",()=>{
    for(const path of ["/reports/manufacturing-kpis","/reports/production/cycle-time","/reports/production/qc-rate","/reports/production/output","/reports/production/material-variance"])
      expect(matchRoutes(reportsRoutes,path),path).not.toBeNull()
  })
  it("loads only the selected report, switches to table mode, and searches all available reports",async()=>{
    mount()
    expect(await screen.findByRole("heading",{name:"Monthly sales order value"})).toBeTruthy()
    expect(mocks.get.mock.calls.map(call=>call[0])).toEqual(["/reports/sales/summary"])
    fireEvent.click(screen.getByRole("button",{name:"Table",exact:true}))
    expect(screen.queryByRole("heading",{name:"Monthly sales order value"})).toBeNull()
    expect(screen.getByRole("table",{name:"Monthly sales orders"})).toBeTruthy()
    fireEvent.change(screen.getByRole("textbox",{name:"Search reports"}),{target:{value:"fulfillment"}})
    fireEvent.click(within(screen.getByRole("region",{name:"Report search results"})).getByRole("button",{name:/Sales Fulfillment/}))
    expect(await screen.findByRole("heading",{name:"Sales Fulfillment",exact:true})).toBeTruthy()
    await waitFor(()=>expect(mocks.get).toHaveBeenCalledWith("/reports/sales/fulfillment",expect.objectContaining({params:expect.objectContaining({date_from:expect.any(String),date_to:expect.any(String)})})))
  })
  it("does not expose or fetch unauthorized reports",async()=>{
    mocks.permissions=new Set(["sales:read"])
    const modules=allowedReportModules(permission=>mocks.permissions.has(permission))
    expect(modules.map(module=>module.id)).toEqual(["sales"])
    expect(selectReport(modules,"finance","finance-summary")?.report.id).toBe("sales-summary")
    mount("/reports?module=finance&report=finance-summary")
    await waitFor(()=>expect(mocks.get).toHaveBeenCalled())
    expect(screen.queryByRole("button",{name:/Finance\s+\d+ reports/})).toBeNull()
    expect(mocks.get.mock.calls.every(call=>String(call[0]).startsWith("/reports/sales/"))).toBe(true)
  })
  it("applies valid date changes only on confirmation without duplicate background requests",async()=>{
    mount("/reports?module=production&report=output&date_from=2026-01-01&date_to=2026-01-31")
    await screen.findByRole("heading",{name:"Planned vs actual output"})
    const before=mocks.get.mock.calls.length
    fireEvent.change(screen.getByLabelText("From date"),{target:{value:"2026-01-05"}})
    expect(mocks.get.mock.calls.length).toBe(before)
    fireEvent.click(screen.getByRole("button",{name:"Apply filters"}))
    await waitFor(()=>expect(mocks.get).toHaveBeenLastCalledWith("/reports/production/output",expect.objectContaining({params:{date_from:"2026-01-05",date_to:"2026-01-31",period:"daily"}})))
  })
})
