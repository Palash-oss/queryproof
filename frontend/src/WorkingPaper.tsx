import { useId, useRef, type CSSProperties } from 'react'
import type { Answer, Outcome, TrustLabel } from './api'
import { formatNumber } from './format'

const LABEL_WORDS: Record<TrustLabel, string> = {
  verified: 'Verified',
  checks_passed: 'Checks passed',
  check_this: 'Check this',
  cant_answer: "Can't answer",
}

interface Props {
  question: string
  /** Null while the question is being answered. */
  outcome: Outcome | null
  onRetry: () => void
}

/** The sheet that shows one answer. */
export function WorkingPaper({ question, outcome, onRetry }: Props) {
  const headingId = useId()
  const heading = useRef<HTMLHeadingElement>(null)

  function retry() {
    // The button disappears once pressed. Without this, keyboard users are sent back to the top.
    heading.current?.focus()
    onRetry()
  }

  return (
    <section className="sheet" aria-labelledby={headingId}>
      <div className="sheet-body">
        <div aria-live="polite" aria-atomic="true">
          <h2 className="asked" id={headingId} ref={heading} tabIndex={-1}>
            {question}
          </h2>
          {outcome === null && <p className="status">Running the query</p>}
          {outcome?.ok === true && <Result answer={outcome.answer} />}
          {outcome?.ok === false && (
            <>
              <p className="status">{outcome.problem.message}</p>
              <p>{outcome.problem.fix}</p>
            </>
          )}
        </div>
        {outcome?.ok === false && (
          <button type="button" className="button" onClick={retry}>
            Try again
          </button>
        )}
      </div>
      {outcome?.ok === true && (
        <details className="sql">
          <summary>Show the SQL</summary>
          <div className="sheet-body">
            <h3>First query</h3>
            <pre>
              <code>{outcome.answer.first_sql}</code>
            </pre>
          </div>
        </details>
      )}
    </section>
  )
}

function Result({ answer }: { answer: Answer }) {
  return (
    <>
      {answer.label !== 'cant_answer' && <Figure answer={answer} />}
      <p className={`verdict ${answer.label}`}>
        <strong>{LABEL_WORDS[answer.label]}</strong> <span>{answer.reason}</span>
      </p>
    </>
  )
}

function Figure({ answer }: { answer: Answer }) {
  const value = answer.rows.length === 1 ? answer.rows[0]?.[0] : undefined
  if (answer.columns.length !== 1 || typeof value !== 'number') {
    return <p className="status">The query ran but didn't give a number.</p>
  }
  const text = formatNumber(value, answer.currency)
  // The stylesheet uses the length to keep long numbers on one line.
  const style = { '--characters': text.length } as CSSProperties
  return (
    <div className="figure" style={style}>
      <p>{text}</p>
    </div>
  )
}
