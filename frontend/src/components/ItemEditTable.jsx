function num(v) {
  if (v === '' || v === null || v === undefined) return null
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}

export default function ItemEditTable({ rows, onRowsChange, onOpenItemAmbiguity }) {
  const update = (i, field, raw) => {
    const next = rows.map((r, j) => {
      if (j !== i) return r
      const row = { ...r, [field]: raw }
      return row
    })
    onRowsChange(next)
  }

  const del = (i) => {
    onRowsChange(rows.filter((_, j) => j !== i))
  }

  const add = () => {
    onRowsChange([
      ...rows,
      {
        name: '',
        hsn_code: null,
        quantity: null,
        unit: 'NOS',
        rate: null,
        discount_percent: 0,
        taxable_amount: null,
        cgst_percent: 0,
        sgst_percent: 0,
        igst_percent: 0,
        total_amount: null,
        extracted_name: '',
        match: {
          query: '',
          matched_name: null,
          score: 0,
          is_auto: false,
          is_ambiguous: false,
          is_new: true,
          candidates: [],
        },
      },
    ])
  }

  return (
    <div className="overflow-x-auto border border-white/10 rounded">
      <table className="min-w-[1100px] w-full text-sm">
        <thead>
          <tr className="text-left bg-white/5 text-white/80">
            <th className="p-2 w-44">Item</th>
            <th className="p-2">HSN</th>
            <th className="p-2">Qty</th>
            <th className="p-2">Unit</th>
            <th className="p-2">Rate</th>
            <th className="p-2">Disc%</th>
            <th className="p-2">Taxable</th>
            <th className="p-2">CGST%</th>
            <th className="p-2">SGST%</th>
            <th className="p-2">IGST%</th>
            <th className="p-2">Total</th>
            <th className="p-2 w-10" />
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-t border-white/10 align-top">
              <td className="p-2">
                <div className="flex items-start gap-2">
                  <input
                    value={row.name ?? ''}
                    onChange={(e) => {
                      const v = e.target.value
                      const next = rows.map((r, j) =>
                        j !== i ? r : { ...r, name: v, extracted_name: v },
                      )
                      onRowsChange(next)
                    }}
                    className="w-full px-2 py-1 rounded bg-white/5 border border-white/10"
                  />
                  <button
                    type="button"
                    className="shrink-0 text-xs text-indigo-300 hover:text-indigo-200 underline"
                    onClick={() => onOpenItemAmbiguity?.(i)}
                  >
                    Match
                  </button>
                </div>
              </td>
              <td className="p-2">
                <input
                  value={row.hsn_code ?? ''}
                  onChange={(e) => update(i, 'hsn_code', e.target.value || null)}
                  className="w-20 px-2 py-1 rounded bg-white/5 border border-white/10"
                />
              </td>
              <td className="p-2">
                <input
                  type="number"
                  min={0}
                  step="any"
                  value={row.quantity ?? ''}
                  onChange={(e) => update(i, 'quantity', num(e.target.value))}
                  className="w-20 px-2 py-1 rounded bg-white/5 border border-white/10"
                />
              </td>
              <td className="p-2">
                <input
                  value={row.unit ?? ''}
                  onChange={(e) => update(i, 'unit', e.target.value)}
                  className="w-16 px-2 py-1 rounded bg-white/5 border border-white/10"
                />
              </td>
              <td className="p-2">
                <input
                  type="number"
                  min={0}
                  step="any"
                  value={row.rate ?? ''}
                  onChange={(e) => update(i, 'rate', num(e.target.value))}
                  className="w-24 px-2 py-1 rounded bg-white/5 border border-white/10"
                />
              </td>
              <td className="p-2">
                <input
                  type="number"
                  min={0}
                  step="any"
                  value={row.discount_percent ?? ''}
                  onChange={(e) => update(i, 'discount_percent', num(e.target.value) ?? 0)}
                  className="w-16 px-2 py-1 rounded bg-white/5 border border-white/10"
                />
              </td>
              <td className="p-2">
                <input
                  type="number"
                  min={0}
                  step="any"
                  value={row.taxable_amount ?? ''}
                  onChange={(e) => update(i, 'taxable_amount', num(e.target.value))}
                  className="w-24 px-2 py-1 rounded bg-white/5 border border-white/10"
                />
              </td>
              <td className="p-2">
                <input
                  type="number"
                  min={0}
                  step="any"
                  value={row.cgst_percent ?? ''}
                  onChange={(e) => update(i, 'cgst_percent', num(e.target.value) ?? 0)}
                  className="w-14 px-2 py-1 rounded bg-white/5 border border-white/10"
                />
              </td>
              <td className="p-2">
                <input
                  type="number"
                  min={0}
                  step="any"
                  value={row.sgst_percent ?? ''}
                  onChange={(e) => update(i, 'sgst_percent', num(e.target.value) ?? 0)}
                  className="w-14 px-2 py-1 rounded bg-white/5 border border-white/10"
                />
              </td>
              <td className="p-2">
                <input
                  type="number"
                  min={0}
                  step="any"
                  value={row.igst_percent ?? ''}
                  onChange={(e) => update(i, 'igst_percent', num(e.target.value) ?? 0)}
                  className="w-14 px-2 py-1 rounded bg-white/5 border border-white/10"
                />
              </td>
              <td className="p-2">
                <input
                  type="number"
                  min={0}
                  step="any"
                  value={row.total_amount ?? ''}
                  onChange={(e) => update(i, 'total_amount', num(e.target.value))}
                  className="w-24 px-2 py-1 rounded bg-white/5 border border-white/10"
                />
              </td>
              <td className="p-2">
                <button
                  type="button"
                  className="text-red-300 hover:text-red-200"
                  onClick={() => del(i)}
                  aria-label="Delete row"
                >
                  ×
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="p-2 border-t border-white/10">
        <button type="button" className="text-sm text-indigo-300 hover:text-indigo-200" onClick={add}>
          + Add row
        </button>
      </div>
    </div>
  )
}
