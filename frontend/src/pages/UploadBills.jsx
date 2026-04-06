import { useState } from 'react'
import { processBill, uploadBills } from '../api/client.js'
import StatusBadge from '../components/StatusBadge.jsx'

export default function UploadBills() {
  const [files, setFiles] = useState([])
  const [billIds, setBillIds] = useState([])
  const [running, setRunning] = useState(false)
  const [results, setResults] = useState({})

  const onPick = (e) => {
    setFiles(Array.from(e.target.files || []))
  }

  const onProcessAll = async () => {
    if (!files.length) return
    setRunning(true)
    setResults({})
    try {
      const up = await uploadBills(files)
      const ids = up.data.bill_ids || []
      setBillIds(ids)

      // PRD constraint: process sequentially.
      for (const id of ids) {
        setResults((prev) => ({ ...prev, [id]: { stage: 'processing' } }))
        try {
          const resp = await processBill(id)
          setResults((prev) => ({ ...prev, [id]: resp.data }))
        } catch (err) {
          setResults((prev) => ({
            ...prev,
            [id]: { success: false, error: err?.response?.data?.detail || err.message },
          }))
        }
      }
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Upload Bills</h1>

      <div className="p-4 border border-white/10 rounded bg-white/5 space-y-3">
        <input type="file" multiple accept=".pdf,.png,.jpg,.jpeg" onChange={onPick} />
        <div className="text-sm text-white/70">
          {files.length ? `${files.length} file(s) selected` : 'Select one or more files.'}
        </div>
        <button
          type="button"
          onClick={onProcessAll}
          disabled={running}
          className="px-3 py-2 rounded bg-indigo-500 hover:bg-indigo-400 disabled:opacity-50"
        >
          {running ? 'Processing...' : 'Process All'}
        </button>
      </div>

      {billIds.length ? (
        <div className="space-y-2">
          <h2 className="font-medium">Processing Results</h2>
          <div className="space-y-2">
            {billIds.map((id) => {
              const r = results[id] || {}
              return (
                <div key={id} className="flex items-center gap-3">
                  <div className="text-sm text-white/70">Bill {id}</div>
                  <StatusBadge status={r.status || (r.success === false ? 'FAILED' : '')} />
                  {r.error ? <div className="text-sm text-red-300">{r.error}</div> : null}
                </div>
              )
            })}
          </div>
        </div>
      ) : null}
    </div>
  )
}

