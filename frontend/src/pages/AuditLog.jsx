import { useEffect, useState } from 'react'
import { getAuditLog } from '../api/client.js'

export default function AuditLog() {
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    let mounted = true
    const run = async () => {
      setLoading(true)
      try {
        const resp = await getAuditLog({ page: 1, pageSize: 20 })
        if (!mounted) return
        setRows(resp.data.items || [])
      } catch (e) {
        // Keep quiet for scaffold.
      } finally {
        setLoading(false)
      }
    }
    run()
    return () => {
      mounted = false
    }
  }, [])

  return (
    <div className="space-y-3">
      <h1 className="text-xl font-semibold">Audit Log</h1>
      {loading ? <div className="text-sm text-white/70">Loading...</div> : null}
      <div className="overflow-auto border border-white/10 rounded bg-white/5">
        <table className="min-w-[640px] w-full text-sm">
          <thead>
            <tr className="text-left bg-white/5">
              <th className="p-3">Time</th>
              <th className="p-3">Bill ID</th>
              <th className="p-3">Action</th>
              <th className="p-3">Status</th>
              <th className="p-3">Detail</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="border-t border-white/10">
                <td className="p-3 text-white/70">{r.created_at || ''}</td>
                <td className="p-3">{r.bill_id}</td>
                <td className="p-3 text-white/80">{r.action}</td>
                <td className="p-3 text-white/80">{r.status}</td>
                <td className="p-3 text-white/70">{r.detail || ''}</td>
              </tr>
            ))}
            {!rows.length && !loading ? (
              <tr>
                <td className="p-3 text-white/60" colSpan={5}>
                  No rows yet.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </div>
  )
}

