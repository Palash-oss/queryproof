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

const ROW = 30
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
      if (element.clientWidth > 0) setWidth(Math.min(element.clientWidth, 820))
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
            <title>{bar.name}</title>
            <text x={names} y={20} textAnchor="end">
              {shorten(bar.name, names)}
            </text>
            <rect x={names + 12} y={5} width={length} height={20} />
            <text x={names + 20 + length} y={20}>
              {write(bar.value)}
            </text>
          </g>
        )
      })}
    </svg>
  )
}

function Columns({ data, width, top, write, label }: BarsProps) {
  const height = 230
  const slot = width / data.bars.length
  const nameWidth = (data.bars[0]?.name.length ?? 0) * CHARACTER + 10
  const nameEvery = Math.ceil(nameWidth / slot)
  const widest = Math.max(...data.bars.map((bar) => write(bar.value).length)) * CHARACTER
  const showNumbers = widest < slot
  return (
    <svg viewBox={`0 0 ${String(width)} ${String(height + 28)}`} role="img" aria-label={label}>
      <line x1={0} x2={width} y1={height} y2={height} />
      {data.bars.map((bar, i) => {
        const tall = (bar.value / top) * (height - 26)
        const middle = i * slot + slot / 2
        return (
          <g key={i}>
            <title>{`${bar.name}: ${write(bar.value)}`}</title>
            <rect x={i * slot + slot * 0.17} y={height - tall} width={slot * 0.66} height={tall} />
            {i % nameEvery === 0 && (
              <text x={middle} y={height + 20} textAnchor="middle">
                {bar.name}
              </text>
            )}
            {showNumbers && (
              <text x={middle} y={height - tall - 8} textAnchor="middle">
                {write(bar.value)}
              </text>
            )}
          </g>
        )
      })}
    </svg>
  )
}
