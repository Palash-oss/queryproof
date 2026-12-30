import { useState } from 'react'
import type { Result, SecondQuery } from '../api'
import { currencyFor, formatNumber } from '../format'
import { Chart } from './Chart'
import { chartData } from './chartable'
import { DataTable } from './DataTable'
import { Sql } from './Sql'
import { download, toCsv } from './table'

type View = 'chart' | 'rows' | 'second'

interface Props {
  result: Result
  sql: string
  second: SecondQuery | null
  /** What to call this result beside the second query's. */
  name: string
  currency: string | null
}

/** A result with more than one value: a chart when that helps, and always the rows. */
export function ResultViews({ result, sql, second, name, currency }: Props) {
  const chart = chartData(result)
  const other = second && !second.agrees ? second.result : null
  const otherChart = chart && chartData(other, chart)
  const [view, setView] = useState<View>(chart ? 'chart' : 'rows')
  const money = chart && currencyFor(chart.column, sql, currency)
  // One scale, so that the two charts can be compared by eye.
  const top = Math.max(
    ...[...(chart?.bars ?? []), ...(otherChart?.bars ?? [])].map((bar) => bar.value),
  )
  const views: [View, string][] = [
    ...(chart ? [['chart', 'Chart'] as [View, string]] : []),
    ['rows', 'Rows'],
    ...(second ? [['second', 'Second query'] as [View, string]] : []),
  ]
  const exported = view === 'second' ? (second?.result ?? null) : result

  return (
    <>
      <div className="views">
        {views.map(([id, words]) => (
          <button
            key={id}
            type="button"
            aria-pressed={view === id}
            onClick={() => {
              setView(id)
            }}
          >
            {words}
          </button>
        ))}
        {exported && (
          <button
            type="button"
            className="link export"
            onClick={() => {
              download('queryproof-result.csv', toCsv(exported))
            }}
          >
            Export CSV
          </button>
        )}
      </div>
      {view === 'chart' && chart && (
        <>
          {otherChart && <h3>{name}</h3>}
          <Chart data={chart} label={name} top={top} currency={money} />
          {otherChart && (
            <>
              <h3>Second query, written another way</h3>
              <Chart data={otherChart} label="Second query" top={top} currency={money} />
            </>
          )}
        </>
      )}
      {view === 'rows' && (
        <>
          {other && !otherChart && <h3>{name}</h3>}
          <DataTable result={result} label="Result" />
          {other && !otherChart && (
            <>
              <h3>Second query, written another way</h3>
              <DataTable result={other} label="Second query's result" />
            </>
          )}
        </>
      )}
      {view === 'second' && second && (
        <>
          <Sql text={second.sql} />
          {second.result && <DataTable result={second.result} label="Second query's result" />}
        </>
      )}
      {exported?.truncated && (
        <p className="meta">
          Only the first {formatNumber(exported.rows.length)} rows are shown and exported. Add a
          filter or a total to your query to see the rest.
        </p>
      )}
    </>
  )
}
