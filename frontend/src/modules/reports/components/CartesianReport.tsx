import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { formatReportValue, numeric, type ChartSpec } from "../utils/reportView"

const PALETTE = ["hsl(var(--primary))", "#0d9488", "#d97706", "#7c3aed", "#dc2626", "#0284c7", "#8796ac", "#c026d3"]

export default function CartesianReport({ spec }: { spec: ChartSpec }) {
  const chartPoints=spec.points.length>180?spec.points.slice(-180):spec.points
  const chartable=chartPoints.some(point=>spec.series.some(s=>numeric(point[s.key])!==null))
  if(!chartable) return <div className="flex min-h-48 items-center justify-center rounded-xl border border-dashed border-border p-5 text-center text-sm text-muted-foreground">No chartable values for this report.</div>
  const common={data:chartPoints,margin:{top:12,right:10,left:0,bottom:5}}
  const tick={fill:"hsl(var(--muted-foreground))",fontSize:11}
  const xAxis=<XAxis dataKey="label" tick={tick} tickLine={false} axisLine={false} minTickGap={20} interval="preserveStartEnd" height={42} />
  const yAxis=<YAxis width={58} tick={tick} axisLine={false} tickLine={false} tickFormatter={value=>formatReportValue(value,spec.unit,true)} />
  const grid=<CartesianGrid stroke="hsl(var(--border))" strokeDasharray="4 4" vertical={false} />
  const tooltip=<Tooltip formatter={(value)=>formatReportValue(value,spec.unit)} contentStyle={{backgroundColor:"hsl(var(--popover))",border:"1px solid hsl(var(--border))",borderRadius:12,color:"hsl(var(--popover-foreground))"}} labelStyle={{fontWeight:600}} cursor={{fill:"hsl(var(--muted) / .55)"}} />
  const legend=spec.series.length>1?<Legend wrapperStyle={{fontSize:"12px",color:"hsl(var(--foreground))"}}/>:null
  return <div className="min-w-0" role="img" aria-label={`${spec.title}. Values are available in the report details below.`}>
    <ResponsiveContainer width="100%" height={258} minWidth={0}>
      {spec.kind==="line" ? <LineChart {...common}>{grid}{xAxis}{yAxis}{tooltip}{legend}<ReferenceLine y={0} stroke="hsl(var(--border))"/>{spec.series.map((s,index)=><Line key={s.key} type="linear" dataKey={s.key} name={s.label} stroke={s.color??PALETTE[index%PALETTE.length]} strokeWidth={2.5} dot={{r:3.5}} activeDot={{r:5}} connectNulls={false} isAnimationActive={false}/>)}</LineChart>
      : <BarChart {...common} barGap={4} barCategoryGap="22%">{grid}{xAxis}{yAxis}{tooltip}{legend}<ReferenceLine y={0} stroke="hsl(var(--border))"/>{spec.series.map((s,index)=><Bar key={s.key} dataKey={s.key} name={s.label} fill={s.color??PALETTE[index%PALETTE.length]} radius={[4,4,0,0]} maxBarSize={44} isAnimationActive={false}/>)}</BarChart>}
    </ResponsiveContainer>
    {spec.points.length>180&&<p className="mt-2 text-xs text-muted-foreground">Showing the latest 180 of {spec.points.length} points. All rows remain in the detail table and export.</p>}
  </div>
}
