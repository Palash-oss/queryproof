import { useId, type ReactNode } from 'react'
import type { CheckState } from '../api'
import { count, formatNumber } from '../format'
import { DataTable } from './DataTable'
import { Finding } from './Finding'
import { Mark } from './Mark'
import type { Evidence, EvidencePages } from './useEvidence'

interface Props {
  id: string
  state: CheckState
  name: string
  /** Small print under the name, such as the table a finding is about. */
  detail?: string
  finding: string
  counts: Record<string, number>
  /** Null when there are no rows to show. */
  evidence: Evidence | null
  /** A button that does something about it. */
  action?: ReactNode
}

/** One line of the paper: the mark in the margin, the finding, and the rows that prove it. */
export function CheckLine({ id, state, name, detail, finding, counts, evidence, action }: Props) {
  const slipId = useId()
  const isOpen = evidence?.open.has(id) ?? false
  const wrong = state === 'problem' || state === 'stopped'
  const pages = evidence?.pages[id]
  return (
    <li className={state}>
      <span>
        <Mark state={state} />
      </span>
      <strong>
        {name}
        {detail !== undefined && <small>{detail}</small>}
      </strong>
      <div className="finding">
        <p>{wrong ? <Finding text={finding} counts={counts} /> : finding}</p>
        {evidence && (
          <button
            type="button"
            className="link"
            aria-expanded={isOpen}
            aria-controls={isOpen ? slipId : undefined}
            onClick={() => {
              evidence.toggle(id)
            }}
          >
            {isOpen ? 'Hide these rows' : 'Show these rows'}{' '}
            <span className="hidden">for {name}</span>
          </button>
        )}
        {action}
      </div>
      {evidence && isOpen && (
        <div className="proof" id={slipId}>
          {pages && (
            <Rows
              name={name}
              pages={pages}
              onMore={() => {
                void evidence.loadMore(id)
              }}
            />
          )}
        </div>
      )}
    </li>
  )
}

function Rows({ name, pages, onMore }: { name: string; pages: EvidencePages; onMore: () => void }) {
  const { result, loading, problem } = pages
  let foot: ReactNode = null
  if (problem) {
    foot = (
      <p role="alert">
        {problem.message} {problem.fix}{' '}
        <button type="button" className="link" onClick={onMore}>
          Try again
        </button>
      </p>
    )
  } else if (loading) {
    foot = <p role="status">Getting the rows…</p>
  } else if (result?.truncated) {
    foot = (
      <button type="button" className="link" onClick={onMore}>
        Show more rows
      </button>
    )
  }
  return (
    <>
      {result && (
        <>
          <p className="proof-title">
            {result.truncated
              ? `The first ${formatNumber(result.rows.length)} rows`
              : count(result.rows.length, 'row')}
          </p>
          <DataTable result={result} label={`Rows behind “${name}”`} />
        </>
      )}
      {foot}
    </>
  )
}
