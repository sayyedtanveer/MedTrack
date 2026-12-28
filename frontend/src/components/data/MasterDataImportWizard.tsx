import { useState, useRef } from "react"
import { Upload, Download, AlertCircle, CheckCircle, FileX, ArrowRight, ArrowLeft, RefreshCw } from "lucide-react"
import { apiClient, extractErrorMessage } from "@/services/api-client"
import { Button } from "@/components/ui/button"

type ImportMode = "CREATE_NEW" | "UPDATE_EXISTING"
type Strategy = "SKIP" | "ALLOW_DUPLICATES" | "FAIL_IMPORT"
type Step = "upload" | "preview" | "complete"

interface MasterDataImportWizardProps {
  moduleName: string
  apiPrefix: string
  onComplete?: () => void
  onCancel?: () => void
}

interface RowIssue {
  row_number: number
  code: string
  name: string
  errors: { column: string; value: string; error: string; kind?: "failed" | "skipped" | "warning" }[]
}

interface PreviewStats {
  session_id: string
  total_rows: number
  valid_rows: number
  error_rows: number
  mode: ImportMode
  potential_duplicates: number
  issues: RowIssue[]
}

interface ImportResult {
  status: "success" | "blocked"
  total_rows: number
  inserted: number
  updated: number
  skipped: number
  failed: number
  not_imported: number
  issues: RowIssue[]
}

function ImportIssues({ issues }: { issues: RowIssue[] }) {
  const [page, setPage] = useState(0)
  const pageSize = 15
  const lastPage = Math.max(0, Math.ceil(issues.length / pageSize) - 1)
  const currentPage = Math.min(page, lastPage)
  if (!issues.length) return null
  return (
    <section className="space-y-3 min-w-0" aria-label="Row-level import issues">
      <h4 className="font-semibold text-slate-800">Rows requiring attention ({issues.length})</h4>
      <div className="max-w-full overflow-x-auto rounded-md border">
        <table className="w-full table-fixed min-w-[440px] text-left text-sm">
          <thead className="bg-slate-100 text-slate-700">
            <tr><th className="w-16 p-2">Excel row</th><th className="w-[28%] p-2">Record</th><th className="w-24 p-2">Status</th><th className="p-2">Reason</th></tr>
          </thead>
          <tbody>
            {issues.slice(currentPage * pageSize, (currentPage + 1) * pageSize).map(row => {
              const warning = row.errors.every(e => e.kind === "warning")
              const skipped = row.errors.every(e => e.kind === "skipped")
              return <tr key={row.row_number} className="border-t align-top">
                <td className="p-2 font-medium">{row.row_number}</td>
                <td className="p-2 break-words">
                  <div className="font-medium">{row.name || "No name"}</div>
                  {row.code && <div className="text-xs text-slate-500">{row.code}</div>}
                </td>
                <td className="p-2 break-words">
                  {warning ? <span className="text-amber-700">Possible duplicate</span>
                    : skipped ? <span className="text-amber-700">Skipped</span>
                    : <span className="text-red-700">Failed</span>}
                </td>
                <td className="p-2 break-words">
                  <ul className="space-y-2">
                    {row.errors.map((e, index) => <li key={index}>
                      <span className="font-medium">{e.column}: </span>{e.error}
                      {e.value && <div className="text-xs text-slate-500 break-all">Value: {e.value}</div>}
                    </li>)}
                  </ul>
                </td>
              </tr>
            })}
          </tbody>
        </table>
      </div>
      {lastPage > 0 && <div className="flex items-center justify-between text-sm">
        <Button size="sm" variant="outline" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>Previous</Button>
        <span>Page {currentPage + 1} of {lastPage + 1}</span>
        <Button size="sm" variant="outline" disabled={currentPage === lastPage} onClick={() => setPage(currentPage + 1)}>Next</Button>
      </div>}
    </section>
  )
}

function Stats({ values }: { values: { label: string; count: number; style: string }[] }) {
  return <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
    {values.map(({label, count, style}) => <div key={label} className={`rounded-md border p-3 text-center ${style}`}>
      <div className="text-xl font-bold">{count}</div><div className="text-xs">{label}</div>
    </div>)}
  </div>
}

function downloadFile(data: Blob, filename: string) {
  const url = window.URL.createObjectURL(new Blob([data]))
  const link = document.createElement("a")
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => window.URL.revokeObjectURL(url), 1000)
}

export function MasterDataImportWizard({ moduleName, apiPrefix, onComplete, onCancel }: MasterDataImportWizardProps) {
  const [step, setStep] = useState<Step>("upload")
  const [mode, setMode] = useState<ImportMode>("CREATE_NEW")
  const [file, setFile] = useState<File | null>(null)
  const [isUploading, setIsUploading] = useState(false)
  const [isDownloading, setIsDownloading] = useState(false)
  const [previewStats, setPreviewStats] = useState<PreviewStats | null>(null)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [duplicateStrategy, setDuplicateStrategy] = useState<Strategy>("SKIP")
  const [isConfirming, setIsConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const contentRef = useRef<HTMLDivElement>(null)

  const changeStep = (next: Step) => {
    setStep(next)
    contentRef.current?.scrollTo?.({ top: 0 })
  }

  const changeMode = (next: ImportMode) => {
    setMode(next)
    setFile(null)
    setPreviewStats(null)
    setResult(null)
    setDuplicateStrategy("SKIP")
    setError(null)
    if (fileInputRef.current) fileInputRef.current.value = ""
  }

  const handleDownloadTemplate = async () => {
    setIsDownloading(true)
    setError(null)
    try {
      const response = await apiClient.get(`${apiPrefix}/import/template`, {
        responseType: "blob", params: { mode },
      })
      downloadFile(response.data, `${moduleName}_${mode === "CREATE_NEW" ? "new" : "update"}_template.xlsx`)
    } catch (err: any) {
      setError(extractErrorMessage(err, "Failed to download template"))
    } finally {
      setIsDownloading(false)
    }
  }

  const handleUpload = async () => {
    if (!file) return
    setIsUploading(true)
    setError(null)
    try {
      const formData = new FormData()
      formData.append("file", file)
      formData.append("mode", mode)
      const response = await apiClient.post<PreviewStats>(`${apiPrefix}/import/preview`, formData)
      // Do not confirm a preview accidentally created in another mode.
      if (response.data.mode && response.data.mode !== mode) throw new Error("Import mode changed. Please upload again.")
      setPreviewStats(response.data)
      setResult(null)
      changeStep("preview")
    } catch (err: any) {
      setError(extractErrorMessage(err, "Failed to upload file"))
    } finally {
      setIsUploading(false)
    }
  }

  const handleConfirm = async () => {
    if (!previewStats) return
    setIsConfirming(true)
    setError(null)
    try {
      const formData = new FormData()
      formData.append("session_id", previewStats.session_id)
      formData.append("duplicate_strategy", mode === "UPDATE_EXISTING" ? "UPDATE" : duplicateStrategy)
      const response = await apiClient.post<ImportResult>(`${apiPrefix}/import/confirm`, formData)
      setResult(response.data)
      if (response.data.status === "blocked") {
        setError("Potential duplicates found. No records imported. Choose a different duplicate strategy or correct the file.")
        contentRef.current?.scrollTo?.({ top: 0 })
        return
      }
      changeStep("complete")
    } catch (err: any) {
      setError(extractErrorMessage(err, "Failed to import data"))
      contentRef.current?.scrollTo?.({ top: 0 })
    } finally {
      setIsConfirming(false)
    }
  }

  const handleDownloadErrors = async () => {
    if (!previewStats) return
    try {
      const response = await apiClient.get(`${apiPrefix}/import/${previewStats.session_id}/errors`, { responseType: "blob" })
      downloadFile(response.data, `${moduleName}_errors.xlsx`)
    } catch (err: any) {
      setError(extractErrorMessage(err, "Failed to download errors"))
      contentRef.current?.scrollTo?.({ top: 0 })
    }
  }

  const duplicates = previewStats?.potential_duplicates ?? 0
  const hasReport = step === "preview" ? (previewStats?.error_rows ?? 0) > 0 : !!result?.issues?.length

  return (
    <div className="flex min-h-0 w-full flex-col max-h-[calc(100dvh-1rem)] bg-white rounded-lg overflow-hidden">
      <header className="shrink-0 border-b px-4 py-4 pr-12 sm:px-6 sm:pr-12">
        <h2 className="text-xl font-bold capitalize text-slate-800">Import {moduleName.replace("-", " ")}</h2>
        {step !== "upload" && <div className="mt-1 text-xs text-slate-500">{mode === "CREATE_NEW" ? "Import new records" : "Update existing records"} · {step === "preview" ? "Preview" : "Results"}</div>}
      </header>
      <div ref={contentRef} data-testid="import-scroll-region" className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4 sm:px-6 space-y-4">
        {error && <div role="alert" className="p-3 bg-red-50 text-red-700 rounded-md flex items-start gap-3 border border-red-200">
          <AlertCircle className="w-5 h-5 shrink-0" />
          <p className="text-sm font-medium break-words min-w-0">{error}</p>
        </div>}

        {step === "upload" && <>
          <fieldset className="space-y-2" disabled={isUploading || isDownloading}>
            <legend className="text-sm font-semibold text-slate-700 mb-2">Import type</legend>
            {([
              ["CREATE_NEW", "Import new records", "Codes are automatically assigned by the existing number series."],
              ["UPDATE_EXISTING", "Update existing records", "Download existing records and keep their system codes unchanged."],
            ] as const).map(([value, title, description]) => <label key={value} className="flex items-start gap-3 rounded-md border p-3 cursor-pointer">
              <input type="radio" name="import-mode" checked={mode === value} onChange={() => changeMode(value)} className="mt-1" />
              <div><div className="font-medium text-slate-800">{title}</div><div className="text-sm text-slate-500">{description}</div></div>
            </label>)}
          </fieldset>
          <div className="p-4 bg-slate-50 rounded-md border border-slate-200">
            <h3 className="font-semibold text-slate-700 mb-2">Step 1: Download Template</h3>
            <p className="text-sm text-slate-600 mb-3">{mode === "CREATE_NEW"
              ? "No ID or Code column is needed. Codes in older spreadsheets are ignored for new imports."
              : "This workbook contains the current records. Edit the details, remove rows you don't want to update, and do not change the Code* column."}</p>
            <Button variant="outline" disabled={isDownloading || isUploading} onClick={handleDownloadTemplate} className="gap-2">
              {isDownloading ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />}
              {mode === "CREATE_NEW" ? "Download Template" : "Download Existing Records"}
            </Button>
          </div>
          <div className="p-4 bg-slate-50 rounded-md border border-slate-200">
            <h3 className="font-semibold text-slate-700 mb-2">Step 2: Upload Data</h3>
            <p className="text-sm text-slate-600 mb-3">Upload the completed Excel file to preview the import.</p>
            <input type="file" accept=".xlsx" className="hidden" ref={fileInputRef} disabled={isUploading} onChange={(e) => { setFile(e.target.files?.[0] ?? null); setError(null) }} />
            <div className="flex items-center gap-3 min-w-0">
              <Button variant="outline" disabled={isUploading} onClick={() => fileInputRef.current?.click()} className="gap-2 shrink-0"><Upload className="w-4 h-4" />Select File</Button>
              <span className="text-sm text-slate-600 truncate" title={file?.name}>{file?.name ?? "No file selected"}</span>
            </div>
          </div>
        </>}

        {step === "preview" && previewStats && <>
          <Stats values={[
            {label:"Total rows",count:previewStats.total_rows,style:"text-blue-700 bg-blue-50"},
            {label:"Valid rows",count:previewStats.valid_rows,style:"text-emerald-700 bg-emerald-50"},
            {label:"Potential duplicates",count:duplicates,style:"text-amber-700 bg-amber-50"},
            {label:"Errors",count:previewStats.error_rows,style:"text-red-700 bg-red-50"},
          ]} />
          {previewStats.error_rows > 0 && <p className="text-sm text-red-700 bg-red-50 rounded-md p-3">Rows with errors will not be saved. Correct them using the error report.</p>}
          {mode === "CREATE_NEW" && <fieldset className="space-y-2" disabled={isConfirming}>
            <legend className="text-sm font-semibold text-slate-700 mb-2">Potential duplicate handling</legend>
            {([
              ["SKIP", "Skip potential duplicates (Recommended)", "Matches on GST, email, name/phone or name will be skipped, not overwritten."],
              ["ALLOW_DUPLICATES", "Import potential duplicates as new", "Use only for genuinely separate records. New system codes will be generated."],
              ["FAIL_IMPORT", "Fail Entire Import", "Stop without saving if a potential duplicate is detected."],
            ] as const).map(([value,title,description]) => <label key={value} className="flex items-start gap-3 border p-3 rounded-md cursor-pointer">
              <input type="radio" name="strategy" checked={duplicateStrategy === value} onChange={() => setDuplicateStrategy(value)} className="mt-1" />
              <div><div className="font-medium text-slate-800">{title}</div><div className="text-sm text-slate-500">{description}</div></div>
            </label>)}
          </fieldset>}
          {mode === "UPDATE_EXISTING" && <p className="text-sm text-slate-600">Only existing codes in this workspace will be updated. Unknown or repeated codes are errors, not new records.</p>}
          <ImportIssues key={result?.status ?? "preview"} issues={result?.status === "blocked" ? result.issues : (previewStats.issues ?? [])} />
        </>}

        {step === "complete" && result && <>
          <div className="text-center">
            {result.failed || result.skipped ? <AlertCircle className="w-9 h-9 mx-auto mb-2 text-amber-600" /> : <CheckCircle className="w-9 h-9 mx-auto mb-2 text-emerald-600" />}
            <h3 className="text-xl font-bold text-slate-800">
              {result.inserted + result.updated === 0 ? "No records imported" : result.failed || result.skipped ? "Import completed with issues" : "Import successful"}
            </h3>
            <p className="text-sm text-slate-600 mt-1">Processed {result.total_rows} Excel rows. Successfully saved records are retained.</p>
          </div>
          <Stats values={[
            {label:"Inserted",count:result.inserted,style:"text-emerald-700 bg-emerald-50"},
            {label:"Updated",count:result.updated,style:"text-blue-700 bg-blue-50"},
            {label:"Skipped",count:result.skipped,style:"text-amber-700 bg-amber-50"},
            {label:"Failed",count:result.failed,style:"text-red-700 bg-red-50"},
          ]} />
          <ImportIssues key="complete" issues={result.issues ?? []} />
          {result.failed > 0 && <p className="text-sm text-slate-600">Correct the failed records in the downloaded Data sheet and upload it again using the same import type. Saved and skipped records are excluded from that sheet.</p>}
        </>}
      </div>

      {/* Outside the scrolling region: primary actions remain visible even on small screens. */}
      <footer data-testid="import-action-footer" className="shrink-0 border-t bg-white px-4 py-3 sm:px-6 flex flex-wrap items-center justify-end gap-2">
        {step === "upload" && <>
          <Button variant="ghost" onClick={onCancel} disabled={isUploading}>Cancel</Button>
          <Button onClick={handleUpload} disabled={!file || isUploading || isDownloading} className="gap-2">
            {isUploading ? <RefreshCw className="w-4 h-4 animate-spin" /> : <ArrowRight className="w-4 h-4" />}Preview Import
          </Button>
        </>}
        {step === "preview" && previewStats && <>
          <Button variant="ghost" disabled={isConfirming} onClick={() => { setResult(null); setError(null); changeStep("upload") }} className="mr-auto gap-2"><ArrowLeft className="w-4 h-4" />Back</Button>
          {hasReport && <Button variant="outline" onClick={handleDownloadErrors} disabled={isConfirming} className="gap-2"><FileX className="w-4 h-4" />Download Error Report</Button>}
          <Button onClick={handleConfirm} disabled={isConfirming || previewStats.valid_rows === 0} className="gap-2">
            {isConfirming ? <RefreshCw className="w-4 h-4 animate-spin" /> : <CheckCircle className="w-4 h-4" />}Confirm &amp; Import
          </Button>
        </>}
        {step === "complete" && result && <>
          {hasReport && <Button variant="outline" onClick={handleDownloadErrors} className="gap-2"><FileX className="w-4 h-4" />Download Error Report</Button>}
          <Button onClick={onComplete}>Finish</Button>
        </>}
      </footer>
    </div>
  )
}
