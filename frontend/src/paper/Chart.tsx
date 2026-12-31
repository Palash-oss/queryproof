import { useLayoutEffect, useRef, useState } from 'react'
import { formatNumber } from '../format'
import type { ChartData } from './chartable'

interface Props {
  data: ChartData
  label: string
  /** The value at full length. Two charts side by side share it. */
  top: number
  currency: string | null
}

const ROW = 36
const CHARACTER = 8.4

const shorten = (name: string, width: number) => {
  const fits = Math.max(3, Math.floor(width / CHARACTER))
  return name.length > fits ? `${name.slice(0, fits - 1)}…` : name
}

/** A plain bar chart with its numbers written on it. The Rows tab has the same data as a table. */
export function Chart({ data, label, top, currency }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(700)

  // Drawn at its real width, so the text stays readable on a phone.
  useLayoutEffect(() => {
    const element = box.current
    if (!element) return
    const observer = new ResizeObserver(() => {
      if (element.clientWidth > 0) setWidth(Math.min(element.clientWidth, 1100))
    })
    observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [])

  const write = (value: number) => formatNumber(Math.round(value * 100) / 100, currency)
  const spoken = data.bars.map((bar) => `${bar.name}: ${write(bar.value)}`).join(', ')
  const Bars = data.overTime ? Columns : Rows
  return (
    <div className="chart" ref={box}>
      <Bars data={data} width={width} top={top || 1} write={write} label={`${label}. ${spoken}`} />
    </div>
  )
}

interface BarsProps {
  data: ChartData
  width: number
  top: number
  write: (value: number) => string
  label: string
}

function Rows({ data, width, top, write, label }: BarsProps) {
  const longest = Math.max(...data.bars.map((bar) => bar.name.length))
  const names = Math.min(longest * CHARACTER, width * 0.32, 180)
  const numbers = Math.max(...data.bars.map((bar) => write(bar.value).length)) * CHARACTER + 10
  const room = Math.max(20, width - names - 12 - numbers)
  const height = data.bars.length * ROW
  return (
    <svg viewBox={`0 0 ${String(width)} ${String(height)}`} role="img" aria-label={label}>
      {data.bars.map((bar, i) => {
        const length = Math.max((bar.value / top) * room, 1)
        return (
          <g key={i} transform={`translate(0 ${String(i * ROW)})`}>
            <title>{`${bar.name}: ${write(bar.value)}`}</title>
            <rect className="track" x={0} y={0} width={width} height={ROW} />
            <line x1={0} x2={width} y1={ROW} y2={ROW} />
            <text x={names} y={23} textAnchor="end">
              {shorten(bar.name, names)}
            </text>
            <rect className="bar" x={names + 12} y={7} width={length} height={22} />
            <text className="amount" x={names + 20 + length} y={23}>
              {write(bar.value)}
            </text>
          </g>
        )
      })}
      <line className="zero" x1={names + 12} x2={names + 12} y1={0} y2={height} />
    </svg>
  )
}

const MONTH = /^\d{4}-\d\d$/

/** "2026-03" reads better as "Mar 2026". Full dates stay as they are. */
const shortDate = (name: string) =>
  MONTH.test(name)
    ? new Date(`${name}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'short', year: 'numeric' })
    : name

/** Round values for the lines behind the columns, from zero up to the top. */
function ticks(top: number): number[] {
  const rough = top / 5
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = ([1, 2, 5].find((n) => n * power >= rough) ?? 10) * power
  return Array.from({ length: Math.floor(top / step) }, (_, i) => (i + 1) * step)
}

function Columns({ data, width, top, write, label }: BarsProps) {
  const height = 250
  const widest = Math.max(...data.bars.map((bar) => write(bar.value).length)) * CHARACTER
  const showNumbers = widest < width / data.bars.length
  // Without room for a number on each column, the lines behind them are labelled instead.
  const lines = showNumbers ? [] : ticks(top)
  const left = showNumbers ? 0 : Math.max(...lines.map((v) => write(v).length), 1) * 7.5 + 8
  const slot = (width - left) / data.bars.length
  const nameWidth = shortDate(data.bars[0]?.name ?? '').length * CHARACTER + 10
  const nameEvery = Math.ceil(nameWidth / slot)
  return (
    <svg viewBox={`0 0 ${String(width)} ${String(height + 28)}`} role="img" aria-label={label}>
      {lines.map((value) => {
        const y = height - (value / top) * (height - 26)
        return (
          <g key={value}>
            <line x1={left} x2={width} y1={y} y2={y} />
            <text className="tick" x={0} y={y + 4}>
              {write(value)}
            </text>
          </g>
        )
      })}
      <line className="zero" x1={left} x2={width} y1={height} y2={height} />
      {data.bars.map((bar, i) => {
        const tall = (bar.value / top) * (height - 26)
        const middle = left + i * slot + slot / 2
        return (
          <g key={i}>
            <title>{`${bar.name}: ${write(bar.value)}`}</title>
            <rect
              className="bar"
              x={middle - Math.min(slot * 0.33, 44)}
              y={height - tall}
              width={Math.min(slot * 0.66, 88)}
              height={tall}
            />
            {i % nameEvery === 0 && (
              <text x={middle} y={height + 20} textAnchor="middle">
                {shortDate(bar.name)}
              </text>
            )}
            {showNumbers && (
              <text className="amount" x={middle} y={height - tall - 8} textAnchor="middle">
                {write(bar.value)}
              </text>
            )}
          </g>
        )
      })}
    </svg>
  )
}
