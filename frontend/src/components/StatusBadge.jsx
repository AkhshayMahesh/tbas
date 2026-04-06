export default function StatusBadge({ status }) {
  const s = status || ''
  let cls = 'bg-white/10 text-white/80'
  if (s.includes('POSTED')) cls = 'bg-green-500/20 text-green-200'
  else if (s.includes('FAILED')) cls = 'bg-red-500/20 text-red-200'
  else if (s.includes('RESOLVED')) cls = 'bg-emerald-500/20 text-emerald-200'
  else if (s.includes('NEEDS') || s.includes('UPLOADED') || s.includes('OCR')) cls = 'bg-amber-500/20 text-amber-200'
  return <span className={`inline-flex px-2 py-1 rounded text-xs ${cls}`}>{s || '—'}</span>
}
