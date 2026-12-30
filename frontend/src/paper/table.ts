import type { Cell, Result } from '../api'

export interface Sort {
  column: number
  direction: 1 | -1
}

/** Up, then down, then back to the order the query gave. */
export function nextSort(sort: Sort | null, column: number): Sort | null {
  if (sort?.column !== column) return { column, direction: 1 }
  return sort.direction === 1 ? { column, direction: -1 } : null
}

/** Blanks stay last whichever way the column is sorted. */
export function sortRows(rows: Cell[][], sort: Sort | null): Cell[][] {
  if (!sort) return rows
  return [...rows].sort((a, b) => {
    const x = a[sort.column] ?? null
    const y = b[sort.column] ?? null
    if (x === null || y === null) return Number(x === null) - Number(y === null)
    const order =
      typeof x === 'number' && typeof y === 'number'
        ? x - y
        : String(x).localeCompare(String(y), undefined, { numeric: true })
    return order * sort.direction
  })
}

/** CSV that a spreadsheet can open without running any text as a formula. */
export function toCsv(result: Result): string {
  const lines = [result.columns.map((column) => column.name), ...result.rows]
  return lines.map((line) => line.map(csvCell).join(',')).join('\r\n')
}

function csvCell(value: Cell): string {
  if (value === null) return ''
  if (typeof value !== 'string') return String(value)
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value
  return /[",\r\n]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe
}

export function download(name: string, text: string) {
  // The first character tells Excel that the file is UTF-8.
  const url = URL.createObjectURL(new Blob(['\uFEFF', text], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => {
    URL.revokeObjectURL(url)
  }, 1000)
}
