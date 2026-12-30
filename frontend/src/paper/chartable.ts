import type { Result } from '../api'

export interface Bar {
  name: string
  value: number
}
export interface ChartData {
  bars: Bar[]
  /** Dates run left to right as columns. Groups are horizontal bars. */
  overTime: boolean
  column: string
}

const DATE = /^\d{4}-\d\d(-\d\d)?$/

/** Two columns with a number and up to 40 rows, starting at zero. Everything else is a table. */
export function chartData(
  result: Result | null | undefined,
  /** Another chart to compare with. Groups then come in the same order. */
  beside: ChartData | null = null,
): ChartData | null {
  if (!result || result.truncated || result.columns.length !== 2) return null
  if (result.rows.length < 2 || result.rows.length > 40) return null
  const bars: Bar[] = []
  for (const [name, value] of result.rows) {
    if (typeof value !== 'number' || value < 0) return null
    bars.push({ name: name === null || name === undefined ? 'blank' : String(name), value })
  }
  const overTime = bars.every((bar) => DATE.test(bar.name))
  if (overTime) bars.sort((a, b) => a.name.localeCompare(b.name))
  else if (beside) {
    const order = beside.bars.map((bar) => bar.name)
    const place = (bar: Bar) => (order.includes(bar.name) ? order.indexOf(bar.name) : order.length)
    bars.sort((a, b) => place(a) - place(b))
  }
  return { bars, overTime, column: result.columns[1]?.name ?? '' }
}
