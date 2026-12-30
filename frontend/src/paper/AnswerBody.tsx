import { useCallback, useState } from 'react'
import { getEvidence, type Answer, type Correction, type Inspection } from '../api'
import { CheckLine } from './CheckLine'
import { Figure } from './Figure'
import { Mark } from './Mark'
import { readAnswer, verdict } from './reading'
import { ResultViews } from './ResultViews'
import { Sql } from './Sql'
import { useEvidence } from './useEvidence'
import type { PaperActions } from './WorkingPaper'

/** A finished answer: the verdict, the result, every check and the SQL. */
export function AnswerBody({ answer, actions }: { answer: Answer; actions: PaperActions }) {
  if (answer.outcome === 'unclear') {
    return (
      <div className="pad">
        <p className="why">{answer.ask ?? answer.reason}</p>
        <div className="choices">
          {answer.choices.slice(0, 3).map((choice) => (
            <button
              key={choice}
              type="button"
              className="button quiet"
              onClick={() => {
                actions.choose(choice)
              }}
            >
              {choice}
            </button>
          ))}
        </div>
      </div>
    )
  }
  if (answer.outcome === 'refused' || !answer.first) {
    return (
      <div className="pad">
        <p className="verdict cant_answer">
          <b>{verdict(answer)}</b>
        </p>
        <p className="why">{answer.reason}</p>
        {answer.add !== null && <p className="asked">{answer.add}</p>}
      </div>
    )
  }
  return <Checked answer={answer} first={answer.first} actions={actions} />
}

function Checked({
  answer,
  first,
  actions,
}: {
  answer: Answer
  first: Inspection
  actions: PaperActions
}) {
  const fetchPage = useCallback(
    (check: string, offset: number, limit: number) => getEvidence(answer.id, check, offset, limit),
    [answer.id],
  )
  const evidence = useEvidence(fetchPage)
  const [sqlOpen, setSqlOpen] = useState(false)
  const { shown, isApplied, number, secondNumber } = readAnswer(answer, first)
  const isStopped = answer.label === 'cant_answer'

  async function print() {
    setSqlOpen(true)
    await evidence.openAll(first.checks.filter((c) => c.has_evidence).map((c) => c.id))
    // Let React draw the rows before the print dialog takes over.
    setTimeout(() => {
      window.print()
    }, 50)
  }

  return (
    <>
      <div className="pad pad-answer">
        {!isStopped && number && <Figure answerId={answer.id} {...number} />}
        <p className={`verdict ${answer.label ?? ''}`}>
          <b>{verdict(answer)}</b>
          {!isStopped && <span>{answer.reason}</span>}
        </p>
        {isStopped && <p className="why">{answer.reason}</p>}
        {isStopped && first.error !== null && !answer.reason.includes(first.error) && (
          <pre className="db-error">{first.error}</pre>
        )}
        {number?.isSuggestion && (
          <p className="meta">
            The large number uses the suggested correction below. Your query gave {number.wrong}.
          </p>
        )}
        {number && secondNumber !== null && (
          <p>
            The second query gave <strong>{secondNumber}</strong>.
          </p>
        )}
        <Author answer={answer} />
        {!isStopped && !number && shown.result && (
          <ResultViews
            result={shown.result}
            sql={shown.sql}
            second={answer.second}
            name={isApplied ? 'Corrected query' : 'First query'}
            currency={answer.currency}
          />
        )}
      </div>
      {first.checks.length > 0 && (
        <ul className="lines" aria-label="Checks">
          {first.checks.map((check, i) => (
            <CheckLine
              key={`${check.id}${String(i)}`}
              {...check}
              evidence={check.has_evidence ? evidence : null}
            />
          ))}
        </ul>
      )}
      {first.correction && (
        <WhatWasCorrected
          correction={first.correction}
          isApplied={isApplied}
          onUse={actions.useSql}
        />
      )}
      <details
        className="sql"
        open={sqlOpen}
        onToggle={(event) => {
          setSqlOpen(event.currentTarget.open)
        }}
      >
        <summary>Show the SQL</summary>
        <div className="pad">
          <h3>{first.correction ? 'First query' : 'Query'}</h3>
          <Sql text={first.sql} />
          {first.correction && (
            <>
              <h3>Corrected query</h3>
              <Sql text={first.correction.inspection.sql} />
            </>
          )}
          {answer.second && (
            <>
              <h3>Second query, written another way</h3>
              <Sql text={answer.second.sql} />
              <p className="meta">
                Two queries can still make the same mistake, so agreement isn&apos;t proof.
              </p>
            </>
          )}
          <p className="sql-actions">
            <button
              type="button"
              className="link"
              onClick={() => {
                actions.editSql(shown.sql)
              }}
            >
              Edit this query
            </button>
            <button
              type="button"
              className="link"
              onClick={() => {
                void print()
              }}
            >
              Print or save as PDF
            </button>
          </p>
        </div>
      </details>
    </>
  )
}

/** Who wrote the query. Prewritten sample queries must never look as if an AI just wrote them. */
function Author({ answer }: { answer: Answer }) {
  switch (answer.written_by) {
    case 'prewritten':
      return <p className="meta">This query was written in advance for the sample shop.</p>
    case 'menu':
      return <p className="meta">Built from your menu choices, without AI.</p>
    case 'ai':
      return (
        <p className="meta">
          An AI wrote the query{answer.model !== null && ` (${answer.model})`}. The database worked
          out the number.
        </p>
      )
    case 'person':
      return null
  }
}

const SIGNS = { same: ' ', removed: '-', added: '+' }
const SPOKEN = { same: '', removed: 'Removed: ', added: 'Added: ' }

function WhatWasCorrected({
  correction,
  isApplied,
  onUse,
}: {
  correction: Correction
  isApplied: boolean
  onUse: (sql: string) => void
}) {
  const { explanation, diff, inspection } = correction
  const left = inspection.checks.filter((check) => check.state !== 'fine')
  return (
    <div className="correction">
      <span>
        <Mark
          state={left.length === 0 ? 'fine' : 'not_checked'}
          words={left.length === 0 ? 'Every check passes after this' : 'Still needs a look'}
        />
      </span>
      <div>
        <h3>{isApplied ? 'What was corrected' : 'Suggested correction'}</h3>
        <p>{explanation}</p>
        {left.length > 0 && (
          <p>It still needs a look: {left.map((check) => check.finding).join(' ')}</p>
        )}
        <div className="diff" role="region" aria-label="Changes, line by line" tabIndex={0}>
          {diff.map((line, i) => (
            <div key={i} className={line.kind}>
              <span className="hidden">{SPOKEN[line.kind]}</span>
              <span aria-hidden="true">{SIGNS[line.kind]} </span>
              {line.text}
            </div>
          ))}
        </div>
        <button
          type="button"
          className="button"
          onClick={() => {
            onUse(inspection.sql)
          }}
        >
          Use the corrected query
        </button>
      </div>
    </div>
  )
}
