import type { ReactNode } from 'react'
import { getColumn, getEvidence, getFileCheck, type Answer, type ColumnProfile } from '../api'
import { formatDate, formatNumber } from '../format'
import { useLoad } from '../useLoad'
import { SAMPLE_ID, useWorkspace } from '../workspace'

const useSampleColumn = (table: string, column: string) => {
  const loaded = useLoad(`sample ${table} ${column}`, (signal) =>
    getColumn(SAMPLE_ID, table, column, signal),
  )
  return loaded.state === 'ready' ? loaded.value : null
}

/** What gets caught, each with a real example from the sample shop. */
export function Catches({ answer }: { answer: Answer | null }) {
  const { datasets } = useWorkspace()
  const sample =
    datasets.state === 'ready' ? datasets.value.find((d) => d.id === SAMPLE_ID) : undefined
  const city = useSampleColumn('customers', 'city')
  const dates = useSampleColumn('orders', 'order_date')
  const status = useSampleColumn('orders', 'status')
  const files = useLoad('sample file check', (signal) => getFileCheck(SAMPLE_ID, signal))
  const spelling =
    files.state === 'ready' ? files.value.find((f) => f.kind === 'mixed_spelling') : undefined
  const leftOut = answer?.first?.checks.find((c) => c.id === 'left_out' && c.state === 'problem')
  const orders = sample?.tables.find((t) => t.name === 'orders')
  const cancelled = status?.common.find((c) => c.value === 'cancelled')?.count

  return (
    <section className="catches" aria-labelledby="catches">
      <div className="section-head">
        <h2 id="catches">Five more ways a number goes wrong</h2>
        <p>None of these gives an error. Each example is from the sample shop.</p>
      </div>
      <ul className="sheet catch-list">
        <Catch
          title="Rows that quietly disappear"
          text={leftOut?.finding ?? 'A join drops every row that finds no match.'}
        >
          {leftOut && answer && <LeftOut answer={answer} />}
        </Catch>
        <Catch
          title="One place, two spellings"
          text={spelling?.finding ?? 'A capital letter or a space splits one group into two.'}
        >
          {city && <Spellings city={city} />}
        </Catch>
        <Catch
          title="Dates your data doesn't have"
          text="Ask about June and you should hear that June isn't there, not get a smaller number."
        >
          {typeof dates?.lowest === 'string' && typeof dates.highest === 'string' && (
            <p className="span-line">
              <span>{formatDate(dates.lowest)}</span>
              <i aria-hidden="true" />
              <span>{formatDate(dates.highest)}</span>
              <em>then nothing</em>
            </p>
          )}
        </Catch>
        <Catch
          title="Words with two meanings"
          text="Say once that sales leaves out cancelled orders, and every query is held to it."
        >
          {status && cancelled !== undefined && (
            <p className="slip-line">
              <b>{formatNumber(cancelled)}</b> of {formatNumber(status.row_count)} orders were
              cancelled
            </p>
          )}
        </Catch>
        <Catch
          title="Questions with no answer"
          text="Ask for profit when there are no costs, and it says so. It doesn't make one up."
        >
          {orders && (
            <p className="slip-line columns-line">
              {orders.columns.map((c) => (
                <code key={c.name}>{c.name}</code>
              ))}
              <em>no cost</em>
            </p>
          )}
        </Catch>
      </ul>
    </section>
  )
}

function Catch({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <li>
      <h3>{title}</h3>
      <p>{text}</p>
      <div className="specimen">{children}</div>
    </li>
  )
}

function Spellings({ city }: { city: ColumnProfile }) {
  const names = city.common.map((c) => String(c.value))
  const split = city.common.filter((c) =>
    names.some(
      (n) => n !== String(c.value) && n.trim().toLowerCase() === String(c.value).trim().toLowerCase(),
    ),
  )
  const most = Math.max(...split.map((c) => c.count), 1)
  if (split.length === 0) return null
  return (
    <ul className="common">
      {split.map((c) => (
        <li key={String(c.value)}>
          <span>{String(c.value)}</span>
          <span className="share" aria-hidden="true">
            <span style={{ width: `${String((c.count / most) * 100)}%` }} />
          </span>
          <span>
            {formatNumber(c.count)} <span className="hidden">customers</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

/** The dropped orders themselves. */
function LeftOut({ answer }: { answer: Answer }) {
  const rows = useLoad(`left out ${answer.id}`, () => getEvidence(answer.id, 'left_out', 0, 20))
  if (rows.state !== 'ready') return null
  const { columns } = rows.value
  const id = columns.findIndex((c) => c.name === 'id')
  if (id < 0) return null
  return (
    <p className="slip-line dropped">
      {rows.value.rows.map((row) => (
        <s key={String(row[id])}>{String(row[id])}</s>
      ))}
    </p>
  )
}
