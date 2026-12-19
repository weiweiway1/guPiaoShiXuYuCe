// Preserve blanks and protect values that a spreadsheet could parse as formulas.
export function csvText(rows) {
  const field = v => {
    if (v == null) return ''
    if (typeof v === 'number') return Number.isFinite(v) ? String(v) : ''
    const s = String(v)
    return '"' + (/^\s*[=+@-]/.test(s) ? "'" : '') + s.replaceAll('"', '""') + '"'
  }
  return rows.map(r => r.map(field).join(',')).join('\r\n')
}

export function downloadCsv(name, rows) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob(['\uFEFF', csvText(rows)], { type: 'text/csv;charset=utf-8' }))
  a.download = name + '.csv'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
