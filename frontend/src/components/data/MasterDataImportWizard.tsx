import { useState, useRef } from "react"
import { Upload, Download, AlertCircle, CheckCircle, FileX, ArrowRight, ArrowLeft, RefreshCw } from "lucide-react"
import { apiClient, extractErrorMessage } from "@/services/api-client"
import { Button } from "@/components/ui/button"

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
  errors: { column: string; value: string; error: string; kind?: "failed" | "skipped" }[]
}

interface PreviewStats {
  session_id: string
  total_rows: number
  valid_rows: number
  error_rows: number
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
    <section className="space-y-3" aria-label="Row-level import issues">
      <h4 className="font-semibold text-slate-800">Rows requiring attention ({issues.length})</h4>
      <div className="overflow-x-auto rounded-md border">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-100 text-slate-700">
            <tr><th className="p-2">Excel row</th><th className="p-2">Record</th><th className="p-2">Status</th><th className="p-2">Reason</th></tr>
          </thead>
          <tbody>
            {issues.slice(currentPage * pageSize, (currentPage + 1) * pageSize).map(row => (
              <tr key={row.row_number} className="border-t align-top">
                <td className="p-2 font-medium">{row.row_number}</td>
                <td className="p-2 break-words min-w-[95px]">
                  <div>{row.code || "No code"}</div>
                  <div className="text-xs text-slate-500">{row.name || "No name"}</div>
                </td>
                <td className="p-2">
                  {row.errors.every(e => e.kind === "skipped")
                    ? <span className="text-amber-700">Skipped</span>
                    : <span className="text-red-700">Failed</span>}
                </td>
                <td className="p-2 break-words min-w-[150px]">
                  <ul className="space-y-2">
                    {row.errors.map((e, index) => <li key={index}>
                      <span className="font-medium">{e.column}: </span>{e.error}
                      {e.value && <div className="text-xs text-slate-500">Value: {e.value}</div>}
                    </li>)}
                  </ul>
                </td>
              </tr>
            ))}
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

type Step = "upload" | "preview" | "complete"

export function MasterDataImportWizard({ moduleName, apiPrefix, onComplete, onCancel }: MasterDataImportWizardProps) {
  const [step, setStep] = useState<Step>("upload")
  const [file, setFile] = useState<File | null>(null)
  const [isUploading, setIsUploading] = useState(false)
  const [previewStats, setPreviewStats] = useState<PreviewStats | null>(null)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [duplicateStrategy, setDuplicateStrategy] = useState<"SKIP" | "UPDATE" | "FAIL_IMPORT">("SKIP")
  const [isConfirming, setIsConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const handleDownloadTemplate = async () => {
    try {
      const response = await apiClient.get(`${apiPrefix}/import/template`, {
        responseType: "blob",
      })
      
      const url = window.URL.createObjectURL(new Blob([response.data]))
      const link = document.createElement("a")
      link.href = url
      link.setAttribute("download", `${moduleName}_template.xlsx`)
      document.body.appendChild(link)
      link.click()
      link.remove()
    } catch (err: any) {
      setError(extractErrorMessage(err, "Failed to download template"))
    }
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setFile(e.target.files[0])
      setError(null)
    }
  }

  const handleUpload = async () => {
    if (!file) return
    setIsUploading(true)
    setError(null)

    try {
      const formData = new FormData()
      formData.append("file", file)
      
      const response = await apiClient.post(`${apiPrefix}/import/preview`, formData)
      
      setPreviewStats(response.data)
      setResult(null)
      setStep("preview")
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
      formData.append("duplicate_strategy", duplicateStrategy)

      const response = await apiClient.post<ImportResult>(`${apiPrefix}/import/confirm`, formData)
      setResult(response.data)
      if (response.data.status === "blocked") {
        setError("Duplicate codes found. No records imported. Choose a different duplicate strategy or correct the file.")
        return
      }
      setStep("complete")
    } catch (err: any) {
      setError(extractErrorMessage(err, "Failed to import data"))
    } finally {
      setIsConfirming(false)
    }
  }

  const handleDownloadErrors = async () => {
    if (!previewStats) return
    try {
      const response = await apiClient.get(`${apiPrefix}/import/${previewStats.session_id}/errors`, {
        responseType: "blob",
      })
      
      const url = window.URL.createObjectURL(new Blob([response.data]))
      const link = document.createElement("a")
      link.href = url
      link.setAttribute("download", `${moduleName}_errors.xlsx`)
      document.body.appendChild(link)
      link.click()
      link.remove()
    } catch (err: any) {
      setError(extractErrorMessage(err, "Failed to download errors"))
    }
  }

  return (
    <div className="bg-white p-6 rounded-lg border shadow-sm max-w-2xl w-full">
      <h2 className="text-xl font-bold mb-6 capitalize text-slate-800">
        Import {moduleName.replace("-", " ")}
      </h2>

      {error && (
        <div className="mb-6 p-4 bg-red-50 text-red-700 rounded-md flex items-start gap-3 border border-red-200">
          <AlertCircle className="w-5 h-5 flex-shrink-0 mt-0.5" />
          <p className="text-sm font-medium">{error}</p>
        </div>
      )}

      {/* Step 1: Upload */}
      {step === "upload" && (
        <div className="space-y-6">
          <div className="p-4 bg-slate-50 rounded-md border border-slate-200">
            <h3 className="font-semibold text-slate-700 mb-2">Step 1: Download Template</h3>
            <p className="text-sm text-slate-600 mb-4">
              Download the Excel template. Do not change the column headers.
            </p>
            <Button variant="outline" onClick={handleDownloadTemplate} className="gap-2">
              <Download className="w-4 h-4" />
              Download Template
            </Button>
          </div>

          <div className="p-4 bg-slate-50 rounded-md border border-slate-200">
            <h3 className="font-semibold text-slate-700 mb-2">Step 2: Upload Data</h3>
            <p className="text-sm text-slate-600 mb-4">
              Upload your completed Excel file to preview the import.
            </p>
            
            <input
              type="file"
              accept=".xlsx"
              className="hidden"
              ref={fileInputRef}
              onChange={handleFileChange}
            />
            
            <div className="flex items-center gap-4">
              <Button 
                variant="outline" 
                onClick={() => fileInputRef.current?.click()}
                className="gap-2"
              >
                <Upload className="w-4 h-4" />
                Select File
              </Button>
              <span className="text-sm text-slate-600 truncate max-w-[200px]">
                {file ? file.name : "No file selected"}
              </span>
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-4">
            <Button variant="ghost" onClick={onCancel}>Cancel</Button>
            <Button 
              onClick={handleUpload} 
              disabled={!file || isUploading}
              className="gap-2"
            >
              {isUploading ? <RefreshCw className="w-4 h-4 animate-spin" /> : <ArrowRight className="w-4 h-4" />}
              Preview Import
            </Button>
          </div>
        </div>
      )}

      {/* Step 2: Preview */}
      {step === "preview" && previewStats && (
        <div className="space-y-6">
          <div className="grid grid-cols-3 gap-4">
            <div className="p-4 bg-blue-50 border border-blue-200 rounded-md text-center">
              <div className="text-2xl font-bold text-blue-700">{previewStats.total_rows}</div>
              <div className="text-xs font-medium text-blue-600 uppercase tracking-wider">Total Rows</div>
            </div>
            <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-md text-center">
              <div className="text-2xl font-bold text-emerald-700">{previewStats.valid_rows}</div>
              <div className="text-xs font-medium text-emerald-600 uppercase tracking-wider">Valid Rows</div>
            </div>
            <div className="p-4 bg-red-50 border border-red-200 rounded-md text-center">
              <div className="text-2xl font-bold text-red-700">{previewStats.error_rows}</div>
              <div className="text-xs font-medium text-red-600 uppercase tracking-wider">Errors</div>
            </div>
          </div>

          {previewStats.error_rows > 0 && (
            <div className="p-4 bg-amber-50 border border-amber-200 rounded-md flex items-start gap-4">
              <AlertCircle className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
              <div>
                <h4 className="font-semibold text-amber-800">Some rows will be skipped</h4>
                <p className="text-sm text-amber-700 mt-1 mb-3">
                  {previewStats.error_rows} rows have validation errors and will be skipped. Download the error report to see what went wrong.
                </p>
                <Button variant="outline" size="sm" onClick={handleDownloadErrors} className="gap-2 bg-white">
                  <FileX className="w-4 h-4" />
                  Download Error Report
                </Button>
              </div>
            </div>
          )}

          <ImportIssues key={result?.status ?? "preview"} issues={result?.status === "blocked" ? result.issues : (previewStats.issues ?? [])} />
          <div className="space-y-3">
            <label className="block text-sm font-semibold text-slate-700">Duplicate Handling Strategy</label>
            <div className="space-y-2">
              <label className="flex items-center gap-3 p-3 border rounded-md cursor-pointer hover:bg-slate-50">
                <input 
                  type="radio" 
                  name="strategy" 
                  value="SKIP" 
                  checked={duplicateStrategy === "SKIP"} 
                  onChange={() => setDuplicateStrategy("SKIP")} 
                  className="w-4 h-4 text-blue-600"
                />
                <div>
                  <div className="font-medium text-slate-800">Skip Duplicates (Recommended)</div>
                  <div className="text-sm text-slate-500">Import valid rows; skip codes already in the system or repeated in this file.</div>
                </div>
              </label>
              
              <label className="flex items-center gap-3 p-3 border rounded-md cursor-pointer hover:bg-slate-50">
                <input 
                  type="radio" 
                  name="strategy" 
                  value="UPDATE" 
                  checked={duplicateStrategy === "UPDATE"} 
                  onChange={() => setDuplicateStrategy("UPDATE")} 
                  className="w-4 h-4 text-blue-600"
                />
                <div>
                  <div className="font-medium text-slate-800">Update Existing</div>
                  <div className="text-sm text-slate-500">Update active records by code; repeated codes use the last valid row.</div>
                </div>
              </label>
              
              <label className="flex items-center gap-3 p-3 border rounded-md cursor-pointer hover:bg-slate-50">
                <input 
                  type="radio" 
                  name="strategy" 
                  value="FAIL_IMPORT" 
                  checked={duplicateStrategy === "FAIL_IMPORT"} 
                  onChange={() => setDuplicateStrategy("FAIL_IMPORT")} 
                  className="w-4 h-4 text-blue-600"
                />
                <div>
                  <div className="font-medium text-slate-800">Fail Entire Import</div>
                  <div className="text-sm text-slate-500">Stop import if any duplicates are found.</div>
                </div>
              </label>
            </div>
          </div>

          <div className="flex justify-between pt-4 border-t">
            <Button variant="ghost" disabled={isConfirming} onClick={() => { setResult(null); setError(null); setStep("upload") }} className="gap-2">
              <ArrowLeft className="w-4 h-4" />
              Back
            </Button>
            <Button 
              onClick={handleConfirm} 
              disabled={isConfirming || previewStats.valid_rows === 0}
              className="gap-2 bg-blue-600 hover:bg-blue-700"
            >
              {isConfirming ? <RefreshCw className="w-4 h-4 animate-spin" /> : <CheckCircle className="w-4 h-4" />}
              Confirm & Import
            </Button>
          </div>
        </div>
      )}

      {/* Step 3: Complete */}
      {step === "complete" && result && (
        <div className="space-y-6">
          <div className="text-center">
            {result.failed || result.skipped ? <AlertCircle className="w-10 h-10 mx-auto mb-3 text-amber-600" /> : <CheckCircle className="w-10 h-10 mx-auto mb-3 text-emerald-600" />}
            <h3 className="text-2xl font-bold text-slate-800">
              {result.inserted + result.updated === 0 ? "No records imported" : result.failed || result.skipped ? "Import completed with issues" : "Import successful"}
            </h3>
            <p className="text-sm text-slate-600 mt-2">Processed {result.total_rows} Excel rows. Successfully saved records are retained.</p>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
            {[
              ["Inserted", result.inserted, "text-emerald-700 bg-emerald-50"],
              ["Updated", result.updated, "text-blue-700 bg-blue-50"],
              ["Skipped", result.skipped, "text-amber-700 bg-amber-50"],
              ["Failed", result.failed, "text-red-700 bg-red-50"],
            ].map(([label, count, style]) => <div key={String(label)} className={`rounded-md border p-3 ${style}`}>
              <div className="text-2xl font-bold">{count}</div><div className="text-xs">{label}</div>
            </div>)}
          </div>
          <ImportIssues key="complete" issues={result.issues ?? []} />
          {result.issues.length > 0 && <div className="space-y-2">
            <Button variant="outline" onClick={handleDownloadErrors} className="gap-2">
              <FileX className="w-4 h-4" /> Download Error Report
            </Button>
            {result.failed > 0 && <p className="text-xs text-slate-600">Correct the failed records in the downloaded Data sheet and upload it again. Already saved and skipped records are excluded from that sheet.</p>}
          </div>}
          <div className="flex justify-end pt-4 border-t">
            <Button onClick={onComplete}>Finish</Button>
          </div>
        </div>
      )}
    </div>
  )
}
