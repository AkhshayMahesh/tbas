import { useEffect, useState } from 'react'
import { refreshMasterData } from '../api/client.js'

export default function Dashboard() {
  const [toast, setToast] = useState(null)

  const onRefresh = async () => {
    try {
      await refreshMasterData()
      setToast('Master data refreshed.')
    } catch (e) {
      setToast(e?.response?.data?.detail || e.message || 'Refresh failed')
    } finally {
      setTimeout(() => setToast(null), 2500)
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Dashboard</h1>
      <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
        <div className="p-4 rounded border border-white/10 bg-white/5">Bills Today (TBD)</div>
        <div className="p-4 rounded border border-white/10 bg-white/5">Bills This Month (TBD)</div>
        <div className="p-4 rounded border border-white/10 bg-white/5">Total Posted (TBD)</div>
        <div className="p-4 rounded border border-white/10 bg-white/5">Pending Review (TBD)</div>
      </div>
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onRefresh}
          className="px-3 py-2 rounded bg-indigo-500 hover:bg-indigo-400"
        >
          Refresh Master Data
        </button>
        {toast ? <div className="text-sm text-white/80">{toast}</div> : null}
      </div>
      <div className="text-white/70 text-sm">
        Upload bills to start the OCR → LLM → fuzzy match → voucher preview pipeline.
      </div>
    </div>
  )
}

