import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  getBill,
  listBillsForReview,
  patchExtract,
  postVoucher,
  previewVoucher,
  resolveExtract,
  skipBill,
} from '../api/client.js'
import ItemEditTable from '../components/ItemEditTable.jsx'

const backendBase = import.meta.env.VITE_BACKEND_URL || 'http://localhost:8000'

function clone(x) {
  return x == null ? x : JSON.parse(JSON.stringify(x))
}

const defaultMatch = () => ({
  query: '',
  matched_name: null,
  score: 0,
  is_auto: false,
  is_ambiguous: false,
  is_new: true,
  candidates: [],
})

function billToRows(extracted, resolved) {
  const items = extracted?.items || []
  const rItems = resolved?.items || []
  return items.map((it, i) => {
    const ri = rItems[i] || {}
    return {
      ...it,
      extracted_name: ri.extracted_name || it.name || '',
      match: ri.match || defaultMatch(),
    }
  })
}

function rowsToExtractedPayload(rows, baseExtracted) {
  const items = rows.map((r) => ({
    name: r.name,
    hsn_code: r.hsn_code,
    quantity: r.quantity,
    unit: r.unit,
    rate: r.rate,
    discount_percent: r.discount_percent ?? 0,
    taxable_amount: r.taxable_amount,
    cgst_percent: r.cgst_percent ?? 0,
    sgst_percent: r.sgst_percent ?? 0,
    igst_percent: r.igst_percent ?? 0,
    total_amount: r.total_amount,
  }))
  return { ...baseExtracted, items }
}

function rowsToResolvedItems(rows) {
  return rows.map((r) => ({
    extracted_name: r.extracted_name || r.name || '',
    match: r.match,
    new_name: r.new_name,
    name: r.name,
    hsn_code: r.hsn_code,
    quantity: r.quantity,
    unit: r.unit,
    rate: r.rate,
    discount_percent: r.discount_percent ?? 0,
    taxable_amount: r.taxable_amount,
    cgst_percent: r.cgst_percent ?? 0,
    sgst_percent: r.sgst_percent ?? 0,
    igst_percent: r.igst_percent ?? 0,
    total_amount: r.total_amount,
  }))
}

function buildResolvePayload(resolvedLocal, extracted) {
  const sm = resolvedLocal.supplier?.match || {}
  const supplier_resolution = sm.is_new
    ? {
        action: 'create_new',
        new_name: resolvedLocal.supplier?.new_name || extracted?.supplier_name || '',
      }
    : { action: 'use_existing', tally_name: sm.matched_name }

  const item_resolutions = (resolvedLocal.items || []).map((it) => {
    const m = it.match || {}
    if (m.is_new) {
      return {
        extracted_name: it.extracted_name,
        action: 'create_new',
        new_name: it.new_name || it.name || '',
      }
    }
    return {
      extracted_name: it.extracted_name,
      action: 'use_existing',
      tally_name: m.matched_name,
    }
  })

  return { supplier_resolution, item_resolutions }
}

function supplierBadgeClass(m) {
  if (!m) return 'bg-white/10 text-white/70'
  if (m.is_new) return 'bg-red-500/20 text-red-200'
  if (m.is_ambiguous) return 'bg-amber-500/20 text-amber-200'
  if (m.is_auto || m.matched_name) return 'bg-green-500/20 text-green-200'
  return 'bg-white/10 text-white/70'
}

function itemBadgeClass(m) {
  return supplierBadgeClass(m)
}

function canPostToTally(status, resolvedLocal, rows) {
  if (status !== 'RESOLVED') return false
  const sm = resolvedLocal?.supplier?.match
  if (!sm?.matched_name || sm.is_new || sm.is_ambiguous) return false
  const items = rowsToResolvedItems(rows || [])
  for (const it of items) {
    const m = it.match || {}
    if (!m.matched_name || m.is_new || m.is_ambiguous) return false
  }
  return true
}

export default function ReviewExtraction() {
  const [queue, setQueue] = useState([])
  const [meta, setMeta] = useState(null)
  const [selectedId, setSelectedId] = useState(null)
  const [bill, setBill] = useState(null)
  const [rows, setRows] = useState([])
  const [editedExtracted, setEditedExtracted] = useState(null)
  const [resolvedLocal, setResolvedLocal] = useState(null)
  const [loading, setLoading] = useState(false)
  const [msg, setMsg] = useState(null)
  const [preview, setPreview] = useState(null)
  const [itemPopover, setItemPopover] = useState(null)

  const loadQueue = useCallback(async () => {
    try {
      const resp = await listBillsForReview()
      setQueue(resp.data.items || [])
      setMeta(resp.data.meta || null)
    } catch (e) {
      setMsg(e?.response?.data?.detail || e.message)
    }
  }, [])

  useEffect(() => {
    loadQueue()
  }, [loadQueue])

  const loadBill = async (id) => {
    setLoading(true)
    setMsg(null)
    try {
      const resp = await getBill(id)
      const b = resp.data
      setBill(b)
      const ex = clone(b.extracted_json) || {}
      const res = clone(b.resolved_json) || {}
      if (!res.supplier) {
        res.supplier = { extracted: ex.supplier_name, match: defaultMatch() }
      }
      if (!Array.isArray(res.items)) res.items = []
      setEditedExtracted(ex)
      setResolvedLocal(res)
      setRows(billToRows(ex, res))
      setSelectedId(id)
    } catch (e) {
      setMsg(e?.response?.data?.detail || e.message)
    } finally {
      setLoading(false)
    }
  }

  const applyRows = (nextRows) => {
    setRows(nextRows)
    setEditedExtracted((ex) => (ex ? rowsToExtractedPayload(nextRows, ex) : ex))
    setResolvedLocal((r) => (r ? { ...r, items: rowsToResolvedItems(nextRows) } : r))
  }

  const saveDraft = async () => {
    if (!selectedId || !editedExtracted) return
    setLoading(true)
    setMsg(null)
    try {
      await patchExtract(selectedId, editedExtracted)
      setMsg('Draft saved.')
      await loadQueue()
    } catch (e) {
      setMsg(e?.response?.data?.detail || e.message)
    } finally {
      setLoading(false)
    }
  }

  const applyMatches = async () => {
    if (!selectedId || !resolvedLocal || !editedExtracted) return
    setLoading(true)
    setMsg(null)
    try {
      const mergedResolved = {
        ...resolvedLocal,
        items: rowsToResolvedItems(rows),
      }
      const sm = mergedResolved.supplier?.match || {}
      if (!sm.is_new && !sm.matched_name) {
        setMsg('Choose or enter a supplier Tally ledger name before applying matches.')
        setLoading(false)
        return
      }
      for (const it of mergedResolved.items || []) {
        const m = it.match || {}
        if (!m.is_new && !m.matched_name) {
          setMsg('Each line item needs a matched Tally stock name, or mark it as new.')
          setLoading(false)
          return
        }
      }
      const payload = buildResolvePayload(mergedResolved, editedExtracted)
      await resolveExtract(selectedId, payload)
      setMsg('Match selections applied.')
      await loadBill(selectedId)
      await loadQueue()
    } catch (e) {
      setMsg(e?.response?.data?.detail || e.message)
    } finally {
      setLoading(false)
    }
  }

  const onPreview = async () => {
    if (!selectedId) return
    setLoading(true)
    setMsg(null)
    try {
      const resp = await previewVoucher(selectedId)
      setPreview(resp.data)
    } catch (e) {
      setMsg(e?.response?.data?.detail || e.message)
    } finally {
      setLoading(false)
    }
  }

  const onPost = async () => {
    if (!selectedId) return
    if (!window.confirm('Post this voucher to Tally?')) return
    setLoading(true)
    setMsg(null)
    try {
      const resp = await postVoucher(selectedId)
      if (resp.data.success) {
        setMsg(`Posted. Voucher: ${resp.data.voucher_number}`)
      } else {
        setMsg(resp.data.error || 'Post failed')
      }
      await loadBill(selectedId)
      await loadQueue()
    } catch (e) {
      setMsg(e?.response?.data?.detail || e.message)
    } finally {
      setLoading(false)
    }
  }

  const onSkip = async () => {
    if (!selectedId) return
    const reason = window.prompt('Skip reason (optional):') || ''
    setLoading(true)
    setMsg(null)
    try {
      await skipBill(selectedId, { reason })
      setMsg('Bill skipped.')
      setBill(null)
      setRows([])
      setEditedExtracted(null)
      setResolvedLocal(null)
      setSelectedId(null)
      await loadQueue()
    } catch (e) {
      setMsg(e?.response?.data?.detail || e.message)
    } finally {
      setLoading(false)
    }
  }

  const sm = resolvedLocal?.supplier?.match

  const totals = useMemo(() => {
    const subtotal = rows.reduce((s, r) => s + (Number(r.taxable_amount) || 0), 0)
    const sumLines = rows.reduce((s, r) => s + (Number(r.total_amount) || 0), 0)
    const grand = Number(editedExtracted?.grand_total) || 0
    const roundOff = Number(editedExtracted?.round_off) || 0
    const totalTax = Number(editedExtracted?.total_tax) || 0
    return { subtotal, sumLines, grand, roundOff, totalTax, warn: Math.abs(sumLines - grand) > 2 }
  }, [rows, editedExtracted])

  const postEnabled = canPostToTally(bill?.status, resolvedLocal, rows)

  const imageUrl =
    selectedId != null ? `${backendBase}/api/v1/bills/${selectedId}/image` : null

  const setSupplierMatch = (patch) => {
    setResolvedLocal((r) => {
      if (!r) return r
      const prev = r.supplier?.match || defaultMatch()
      return {
        ...r,
        supplier: {
          ...r.supplier,
          match: { ...prev, ...patch },
        },
      }
    })
  }

  const updateRowMatch = (index, patch) => {
    setRows((prev) => {
      const next = prev.map((row, i) =>
        i !== index
          ? row
          : {
              ...row,
              match: { ...(row.match || defaultMatch()), ...patch },
            },
      )
      setEditedExtracted((ex) => (ex ? rowsToExtractedPayload(next, ex) : ex))
      setResolvedLocal((r) => (r ? { ...r, items: rowsToResolvedItems(next) } : r))
      return next
    })
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <h1 className="text-xl font-semibold">Review &amp; Post</h1>
        <button
          type="button"
          onClick={loadQueue}
          className="text-sm px-3 py-2 rounded bg-white/10 hover:bg-white/15"
        >
          Refresh queue
        </button>
      </div>
      {meta ? (
        <div className="text-xs text-white/50">
          Fuzzy auto-accept ≥{meta.fuzzy_auto_accept}; show candidates ≥{meta.fuzzy_show_candidates}
        </div>
      ) : null}
      {msg ? <div className="text-sm text-amber-200">{msg}</div> : null}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 min-h-[480px]">
        <div className="lg:col-span-3 border border-white/10 rounded bg-white/5 overflow-hidden flex flex-col">
          <div className="px-3 py-2 border-b border-white/10 text-sm font-medium text-white/80">
            Queue
          </div>
          <div className="overflow-y-auto max-h-[70vh]">
            {queue.map((q) => (
              <button
                key={q.id}
                type="button"
                onClick={() => loadBill(q.id)}
                className={`w-full text-left px-3 py-2 border-b border-white/5 hover:bg-white/10 ${
                  selectedId === q.id ? 'bg-indigo-500/20' : ''
                }`}
              >
                <div className="text-sm truncate">{q.filename}</div>
                <div className="text-xs text-white/50">
                  {q.status}
                  {q.supplier_name ? ` · ${q.supplier_name}` : ''}
                </div>
              </button>
            ))}
            {!queue.length ? (
              <div className="p-3 text-sm text-white/50">No bills in review. Upload and process first.</div>
            ) : null}
          </div>
        </div>

        <div className="lg:col-span-9 space-y-4">
          {!selectedId ? (
            <div className="text-white/60 text-sm">Select a bill from the queue.</div>
          ) : loading && !bill ? (
            <div className="text-white/60 text-sm">Loading…</div>
          ) : bill ? (
            <>
              {bill.status === 'NEEDS_TALLY_SETUP' ? (
                <div className="p-3 rounded border border-amber-500/40 bg-amber-500/10 text-sm text-amber-100">
                  This bill needs master data in Tally. Create the missing ledger/stock items in Tally, then use
                  Dashboard → <span className="font-medium">Refresh Master Data</span>, and re-run matching (re-process
                  bill or adjust matches below).
                </div>
              ) : null}

              <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
                <div className="border border-white/10 rounded bg-black/30 overflow-hidden min-h-[360px] flex flex-col">
                  <div className="px-3 py-2 border-b border-white/10 text-sm text-white/70">
                    Bill preview
                  </div>
                  <div className="flex-1 overflow-auto p-2">
                    {bill.file_type === 'pdf' ? (
                      <object data={imageUrl} type="application/pdf" className="w-full h-[520px] rounded" />
                    ) : (
                      <img
                        src={imageUrl}
                        alt="Bill"
                        className="max-w-full h-auto rounded border border-white/10"
                      />
                    )}
                  </div>
                </div>

                <div className="space-y-4">
                  <div className="p-4 border border-white/10 rounded bg-white/5 space-y-3">
                    <div className="text-sm font-medium text-white/80">Bill header</div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <label className="text-xs text-white/60 space-y-1 block">
                        Supplier name (extracted)
                        <input
                          value={editedExtracted?.supplier_name ?? ''}
                          onChange={(e) =>
                            setEditedExtracted((ex) => ({ ...ex, supplier_name: e.target.value }))
                          }
                          className="w-full px-3 py-2 rounded bg-white/5 border border-white/10 text-sm"
                        />
                      </label>
                      <label className="text-xs text-white/60 space-y-1 block">
                        GSTIN
                        <input
                          value={editedExtracted?.supplier_gstin ?? ''}
                          onChange={(e) =>
                            setEditedExtracted((ex) => ({ ...ex, supplier_gstin: e.target.value }))
                          }
                          className="w-full px-3 py-2 rounded bg-white/5 border border-white/10 text-sm"
                        />
                      </label>
                      <label className="text-xs text-white/60 space-y-1 block">
                        Invoice number
                        <input
                          value={editedExtracted?.invoice_number ?? ''}
                          onChange={(e) =>
                            setEditedExtracted((ex) => ({ ...ex, invoice_number: e.target.value }))
                          }
                          className="w-full px-3 py-2 rounded bg-white/5 border border-white/10 text-sm"
                        />
                      </label>
                      <label className="text-xs text-white/60 space-y-1 block">
                        Invoice date (YYYY-MM-DD)
                        <input
                          value={editedExtracted?.invoice_date ?? ''}
                          onChange={(e) =>
                            setEditedExtracted((ex) => ({ ...ex, invoice_date: e.target.value }))
                          }
                          className="w-full px-3 py-2 rounded bg-white/5 border border-white/10 text-sm"
                        />
                      </label>
                    </div>

                    <div className="space-y-2">
                      <div className="text-xs text-white/60">Tally supplier match</div>
                      <div className={`inline-flex px-2 py-1 rounded text-xs ${supplierBadgeClass(sm)}`}>
                        {sm?.is_auto && sm?.matched_name
                          ? `Matched: ${sm.matched_name} (${sm.score})`
                          : sm?.is_ambiguous
                            ? `Review: top suggestion ${sm.matched_name || '—'} (${sm.score})`
                            : sm?.is_new
                              ? 'New / no confident match'
                              : sm?.matched_name || '—'}
                      </div>

                      {sm?.is_ambiguous ? (
                        <div className="flex flex-col gap-2">
                          <div className="text-xs text-white/50">Pick a candidate:</div>
                          <div className="flex flex-wrap gap-2">
                            {(sm.candidates || []).map(([name, score]) => (
                              <button
                                key={name}
                                type="button"
                                className="px-2 py-1 rounded bg-white/10 hover:bg-white/15 text-xs"
                                onClick={() =>
                                  setSupplierMatch({
                                    matched_name: name,
                                    is_ambiguous: false,
                                    is_new: false,
                                    is_auto: true,
                                    score,
                                  })
                                }
                              >
                                {name} ({score})
                              </button>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      {(sm?.is_new || sm?.is_ambiguous) && (
                        <label className="text-xs text-white/60 space-y-1 block">
                          Tally ledger name (exact)
                          <input
                            value={sm?.matched_name ?? ''}
                            onChange={(e) =>
                              setSupplierMatch({
                                matched_name: e.target.value || null,
                                is_new: false,
                                is_ambiguous: false,
                                is_auto: true,
                              })
                            }
                            className="w-full px-3 py-2 rounded bg-white/5 border border-white/10 text-sm"
                          />
                        </label>
                      )}

                      <label className="flex items-center gap-2 text-xs text-white/70">
                        <input
                          type="checkbox"
                          checked={!!resolvedLocal?.supplier?.match?.is_new}
                          onChange={(e) => {
                            const on = e.target.checked
                            setResolvedLocal((r) => {
                              if (!r) return r
                              const m = r.supplier?.match || defaultMatch()
                              return {
                                ...r,
                                supplier: {
                                  ...r.supplier,
                                  match: {
                                    ...m,
                                    is_new: on,
                                    is_ambiguous: false,
                                    matched_name: on ? null : m.matched_name,
                                  },
                                  new_name: r.supplier?.new_name || editedExtracted?.supplier_name,
                                },
                              }
                            })
                          }}
                        />
                        Mark supplier as new in Tally (needs setup)
                      </label>
                      {resolvedLocal?.supplier?.match?.is_new ? (
                        <label className="text-xs text-white/60 space-y-1 block">
                          New name to create in Tally
                          <input
                            value={resolvedLocal?.supplier?.new_name ?? ''}
                            onChange={(e) =>
                              setResolvedLocal((r) =>
                                r ? { ...r, supplier: { ...r.supplier, new_name: e.target.value } } : r,
                              )
                            }
                            className="w-full px-3 py-2 rounded bg-white/5 border border-white/10 text-sm"
                          />
                        </label>
                      ) : null}
                    </div>
                  </div>

                  <div className="space-y-2">
                    <div className="text-sm font-medium text-white/80">Line items</div>
                    <ItemEditTable
                      rows={rows}
                      onRowsChange={(next) => applyRows(next)}
                      onOpenItemAmbiguity={(i) => setItemPopover(itemPopover === i ? null : i)}
                    />
                    {itemPopover != null && rows[itemPopover] ? (
                      <div className="p-3 rounded border border-white/10 bg-white/5 text-sm space-y-2">
                        <div className="text-white/70 text-xs">
                          Match for: <span className="text-white">{rows[itemPopover].name}</span>
                        </div>
                        <div className={`inline-flex px-2 py-1 rounded text-xs ${itemBadgeClass(rows[itemPopover].match)}`}>
                          score {(rows[itemPopover].match || {}).score}
                        </div>
                        <div className="flex flex-wrap gap-2">
                          {((rows[itemPopover].match || {}).candidates || []).map(([name, score]) => (
                            <button
                              key={name}
                              type="button"
                              className="px-2 py-1 rounded bg-white/10 hover:bg-white/15 text-xs"
                              onClick={() => {
                                updateRowMatch(itemPopover, {
                                  matched_name: name,
                                  is_ambiguous: false,
                                  is_new: false,
                                  is_auto: true,
                                  score,
                                })
                                setItemPopover(null)
                              }}
                            >
                              {name} ({score})
                            </button>
                          ))}
                        </div>
                        <label className="text-xs text-white/60 space-y-1 block">
                          Type exact Tally stock item name
                          <input
                            value={rows[itemPopover].match?.matched_name ?? ''}
                            onChange={(e) =>
                              updateRowMatch(itemPopover, {
                                matched_name: e.target.value || null,
                                is_new: false,
                                is_ambiguous: false,
                                is_auto: true,
                              })
                            }
                            className="w-full px-3 py-2 rounded bg-white/5 border border-white/10 text-sm"
                          />
                        </label>
                        <label className="flex items-center gap-2 text-xs text-white/70">
                          <input
                            type="checkbox"
                            checked={!!rows[itemPopover].match?.is_new}
                            onChange={(e) =>
                              updateRowMatch(itemPopover, {
                                is_new: e.target.checked,
                                is_ambiguous: false,
                                matched_name: e.target.checked ? null : rows[itemPopover].match?.matched_name,
                              })
                            }
                          />
                          New stock item (create in Tally first)
                        </label>
                        {rows[itemPopover].match?.is_new ? (
                          <label className="text-xs text-white/60 space-y-1 block">
                            New item name
                            <input
                              value={rows[itemPopover].new_name ?? ''}
                              onChange={(e) => {
                                const v = e.target.value
                                setRows((prev) => {
                                  const next = prev.map((row, j) =>
                                    j !== itemPopover ? row : { ...row, new_name: v },
                                  )
                                  setEditedExtracted((ex) => (ex ? rowsToExtractedPayload(next, ex) : ex))
                                  setResolvedLocal((r) =>
                                    r ? { ...r, items: rowsToResolvedItems(next) } : r,
                                  )
                                  return next
                                })
                              }}
                              className="w-full px-3 py-2 rounded bg-white/5 border border-white/10 text-sm"
                            />
                          </label>
                        ) : null}
                        <button
                          type="button"
                          className="text-xs text-white/60 hover:text-white"
                          onClick={() => setItemPopover(null)}
                        >
                          Close
                        </button>
                      </div>
                    ) : null}
                  </div>

                  <div className="p-4 border border-white/10 rounded bg-white/5 space-y-2">
                    <div className="text-sm font-medium text-white/80">Totals</div>
                    <div className="grid grid-cols-2 gap-2 text-sm">
                      <div className="text-white/60">Subtotal (taxable sum)</div>
                      <div>{totals.subtotal.toFixed(2)}</div>
                      <div className="text-white/60">Total tax (from extraction)</div>
                      <div>{totals.totalTax.toFixed(2)}</div>
                      <div className="text-white/60">Round off</div>
                      <div>{totals.roundOff.toFixed(2)}</div>
                      <div className="text-white/60">Grand total (extracted)</div>
                      <div>{totals.grand.toFixed(2)}</div>
                      <div className="text-white/60">Sum of line totals</div>
                      <div className={totals.warn ? 'text-amber-300' : ''}>{totals.sumLines.toFixed(2)}</div>
                    </div>
                    {totals.warn ? (
                      <div className="text-xs text-amber-300">
                        Line totals differ from grand total by more than ₹2.
                      </div>
                    ) : null}
                  </div>

                  <div className="flex flex-wrap gap-2 items-center">
                    <button
                      type="button"
                      onClick={saveDraft}
                      disabled={loading}
                      className="px-3 py-2 rounded bg-white/10 hover:bg-white/15 disabled:opacity-50"
                    >
                      Save draft
                    </button>
                    <button
                      type="button"
                      onClick={applyMatches}
                      disabled={loading}
                      className="px-3 py-2 rounded bg-indigo-500 hover:bg-indigo-400 disabled:opacity-50"
                    >
                      Apply match selections
                    </button>
                    <button
                      type="button"
                      onClick={onPreview}
                      disabled={loading}
                      className="px-3 py-2 rounded bg-white/10 hover:bg-white/15 disabled:opacity-50"
                    >
                      Preview voucher
                    </button>
                    <button
                      type="button"
                      onClick={onPost}
                      disabled={loading || !postEnabled}
                      className="px-3 py-2 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40"
                      title={
                        postEnabled
                          ? 'Post to Tally'
                          : 'Resolve all red/amber matches and ensure status is RESOLVED'
                      }
                    >
                      Post to Tally
                    </button>
                    <button
                      type="button"
                      onClick={onSkip}
                      disabled={loading}
                      className="px-3 py-2 rounded bg-red-500/20 hover:bg-red-500/30 text-red-200 disabled:opacity-50"
                    >
                      Skip bill
                    </button>
                  </div>
                </div>
              </div>
            </>
          ) : null}
        </div>
      </div>

      {preview ? (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center p-4 z-50">
          <div className="bg-slate-900 border border-white/10 rounded max-w-3xl w-full max-h-[85vh] overflow-hidden flex flex-col">
            <div className="px-4 py-3 border-b border-white/10 flex justify-between items-center">
              <div className="font-medium">Voucher preview</div>
              <button type="button" className="text-white/60 hover:text-white" onClick={() => setPreview(null)}>
                Close
              </button>
            </div>
            <div className="p-4 overflow-y-auto space-y-3 text-sm">
              <pre className="text-xs text-white/80 whitespace-pre-wrap">
                {JSON.stringify(preview.voucher_preview, null, 2)}
              </pre>
              <details>
                <summary className="cursor-pointer text-white/70">XML (truncated)</summary>
                <pre className="mt-2 text-xs text-white/60 whitespace-pre-wrap break-all">
                  {(preview.voucher_xml || '').slice(0, 4000)}
                  {(preview.voucher_xml || '').length > 4000 ? '…' : ''}
                </pre>
              </details>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}
