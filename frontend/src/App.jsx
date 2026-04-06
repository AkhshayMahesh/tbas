import { useEffect, useState } from 'react'
import { Routes, Route, Link, useNavigate } from 'react-router-dom'
import { getTallyStatus } from './api/client.js'

import Dashboard from './pages/Dashboard.jsx'
import UploadBills from './pages/UploadBills.jsx'
import ReviewExtraction from './pages/ReviewExtraction.jsx'
import AuditLog from './pages/AuditLog.jsx'
import ResolveAmbiguity from './pages/ResolveAmbiguity.jsx'
import Settings from './pages/Settings.jsx'

function TallyHeader({ ok, error }) {
  const color = ok ? 'bg-green-500' : 'bg-red-500'
  return (
    <div className="flex items-center gap-2 px-3 py-3 border-b border-white/10">
      <span className={`h-3 w-3 rounded-full ${color}`} />
      <div className="min-w-0">
        <div className="text-sm font-medium text-white">
          {ok ? 'Tally Connected' : 'Tally Offline'}
        </div>
        {error ? <div className="text-xs text-white/70 truncate">{error}</div> : null}
      </div>
    </div>
  )
}

export default function App() {
  const [tally, setTally] = useState({ ok: false, error: null })
  const navigate = useNavigate()

  useEffect(() => {
    let mounted = true

    const poll = async () => {
      try {
        const resp = await getTallyStatus()
        if (!mounted) return
        setTally({ ok: !!resp.data?.ok, error: resp.data?.error || null })
      } catch (e) {
        if (!mounted) return
        setTally({ ok: false, error: e?.response?.data?.detail || e.message || 'offline' })
      }
    }

    poll()
    const t = setInterval(poll, 30000)
    return () => {
      mounted = false
      clearInterval(t)
    }
  }, [])

  return (
    <div className="min-h-screen bg-slate-950 text-white flex">
      <aside className="w-64 border-r border-white/10">
        <TallyHeader ok={tally.ok} error={tally.error} />
        <nav className="flex flex-col gap-1 p-2">
          <Link to="/" className="rounded px-3 py-2 hover:bg-white/10">
            Dashboard
          </Link>
          <Link to="/upload" className="rounded px-3 py-2 hover:bg-white/10">
            Upload Bills
          </Link>
          <Link to="/review" className="rounded px-3 py-2 hover:bg-white/10">
            Review &amp; Post
          </Link>
          <Link to="/resolve" className="rounded px-3 py-2 hover:bg-white/10">
            Resolve Ambiguity
          </Link>
          <Link to="/audit" className="rounded px-3 py-2 hover:bg-white/10">
            Audit Log
          </Link>
          <Link to="/settings" className="rounded px-3 py-2 hover:bg-white/10">
            Settings
          </Link>
        </nav>
        <div className="p-3 text-xs text-white/60">
          <button
            className="underline hover:text-white"
            onClick={() => navigate('/upload')}
            type="button"
          >
            Start by uploading bills
          </button>
        </div>
      </aside>
      <main className="flex-1 p-6">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/upload" element={<UploadBills />} />
          <Route path="/review" element={<ReviewExtraction />} />
          <Route path="/resolve" element={<ResolveAmbiguity />} />
          <Route path="/audit" element={<AuditLog />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
      </main>
    </div>
  )
}

