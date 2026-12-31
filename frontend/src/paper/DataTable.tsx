import { useMemo, useRef, useState } from 'react'
import type { Result } from '../api'
import { formatCell } from '../format'
import { findRepeats, isJoined, nextSort, sortRows, type Sort } from './table'
import { usePrinting } from './usePrinting'

const WINDOW_FROM = 200
const ROW_HEIGHT = 38
const OVERSCAN = 12

interface Props {
  result: Result
  /** What the rows are, for screen readers. */
  label: string
  sortable?: boolean
}

/** Rows and columns. A long table draws only the rows near the ones in view. */
export function DataTable({ result, label, sortable = true }: Props) {
  const [sort, setSort] = useState<Sort | null>(null)
  const [first, setFirst] = useState(0)
  const [rowHeight, setRowHeight] = useState(ROW_HEIGHT)
  const [visible, setVisible] = useState(20)
  const body = useRef<HTMLTableSectionElement>(null)
  const printing = usePrinting()
  const { columns } = result
  const rows = useMemo(() => sortRows(result.rows, sort), [result.rows, sort])
  const repeats = useMemo(() => findRepeats(columns, rows), [columns, rows])

  if (rows.length === 0) return <p className="slip empty">No rows.</p>

  const windowed = rows.length > WINDOW_FROM && !printing
  const from = windowed ? Math.max(0, Math.min(first, rows.length - 1) - OVERSCAN) : 0
  const to = windowed ? Math.min(rows.length, first + visible + OVERSCAN) : rows.length
  const span = columns.length + 1

  function onScroll(slip: HTMLElement) {
    if (!windowed) return
    const drawn = body.current?.querySelector('tr[data-row]')?.getBoundingClientRect().height ?? 0
    const height = drawn > 0 ? drawn : rowHeight
    setRowHeight(height)
    setVisible(Math.ceil(slip.clientHeight / height))
    setFirst(Math.floor(slip.scrollTop / height))
  }

  return (
    <div
      className="slip"
      role="region"
      aria-label={label}
      tabIndex={0}
      onScroll={(event) => {
        onScroll(event.currentTarget)
      }}
    >
      <table className="grid" aria-label={label} aria-rowcount={rows.length + 1}>
        <thead>
          <tr aria-rowindex={1}>
            <th scope="col">
              <span className="hidden">Row</span>
            </th>
            {columns.map((column, i) => {
              const direction = sort?.column === i ? sort.direction : null
              const className = column.type === 'number' ? 'right' : undefined
              if (!sortable) {
                return (
                  <th key={i} scope="col" className={className}>
                    <span className="head">{column.name}</span>
                  </th>
                )
              }
              return (
                <th
                  key={i}
                  scope="col"
                  className={className}
                  aria-sort={
                    direction === null ? 'none' : direction === 1 ? 'ascending' : 'descending'
                  }
                >
                  <button
                    type="button"
                    className="head"
                    onClick={() => {
                      setSort(nextSort(sort, i))
                    }}
                  >
                    {column.name}
                    {direction !== null && (
                      <span aria-hidden="true">{direction === 1 ? ' ↑' : ' ↓'}</span>
                    )}
                  </button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody ref={body}>
          {from > 0 && <Gap span={span} height={from * rowHeight} />}
          {rows.slice(from, to).map((row, i) => {
            const index = from + i
            return (
              <tr
                key={index}
                data-row={index}
                data-repeat={repeats?.[index] ?? undefined}
                aria-rowindex={index + 2}
              >
                <td className="row-number">{index + 1}</td>
                {columns.map((column, c) => {
                  const value = row[c] ?? null
                  const text = formatCell(value, column.name)
                  return (
                    <td
                      key={c}
                      className={
                        [
                          column.type === 'number' && 'right',
                          repeats !== null && !isJoined(column.name) && 'owner',
                        ]
                          .filter(Boolean)
                          .join(' ') || undefined
                      }
                      title={text.length > 30 ? text : undefined}
                    >
                      {value === null ? <span className="blank-cell">blank</span> : text}
                    </td>
                  )
                })}
              </tr>
            )
          })}
          {to < rows.length && <Gap span={span} height={(rows.length - to) * rowHeight} />}
        </tbody>
      </table>
    </div>
  )
}

/** Holds the space of the rows that aren't drawn. */
function Gap({ span, height }: { span: number; height: number }) {
  return (
    <tr aria-hidden="true" className="gap">
      <td colSpan={span} style={{ height }} />
    </tr>
  )
}
