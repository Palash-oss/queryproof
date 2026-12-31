import type { Cell, Column, Result } from '../api'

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

/** In double-count evidence, a joined table's columns are written as "i.price". */
export const isJoined = (column: string) => column.includes('.')

type Place = 'first' | 'middle' | 'last'
export type Repeat = Place | `even-${Place}` | null

/**
 * Double-count evidence repeats a row's own values once for each match. This says where each such
 * group starts and ends, so the table can bracket it. Null when the rows are some other evidence.
 */
export function findRepeats(columns: Column[], rows: Cell[][]): Repeat[] | null {
  if (columns[0]?.name !== 'times_counted') return null
  const own = columns.flatMap((column, i) => (isJoined(column.name) ? [] : [i]))
  const keys = rows.map((row) => JSON.stringify(own.map((i) => row[i] ?? null)))
  let group = 0
  return keys.map((key, i): Repeat => {
    const starts = key !== keys[i - 1]
    const ends = key !== keys[i + 1]
    if (starts) group++
    if (starts && ends) return null
    const place: Place = starts ? 'first' : ends ? 'last' : 'middle'
    return group % 2 === 0 ? `even-${place}` : place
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
