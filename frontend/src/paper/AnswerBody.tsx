import { useCallback, useState } from 'react'
import { getEvidence, type Answer, type Check, type Correction, type Inspection } from '../api'
import { count } from '../format'
import { asText } from './asText'
import { BreakItDown } from './BreakItDown'
import { CheckLine } from './CheckLine'
import { Figure } from './Figure'
import { Mark } from './Mark'
import { readAnswer } from './reading'
import { ResultViews } from './ResultViews'
import { Sql } from './Sql'
import { Stamp } from './Stamp'
import { download, toCsv } from './table'
import { useEvidence } from './useEvidence'
import type { PaperActions } from './WorkingPaper'

/** A finished answer: the verdict, the result, every check and the SQL. */
export function AnswerBody({ answer, actions }: { answer: Answer; actions: PaperActions }) {
  if (answer.outcome === 'unclear') {
    return (
      <div className="pad">
        <ReadAs answer={answer} />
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
        <ReadAs answer={answer} />
        <div className="verdict">
          <Stamp answer={answer} />
          <p className="why">{answer.reason}</p>
        </div>
        {answer.add !== null && (
          <p className="to-add">
            <strong>What to add</strong> {answer.add}
          </p>
        )}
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
        <ReadAs answer={answer} />
        <div className={number && !isStopped ? 'result-head' : 'result-head no-number'}>
          {!isStopped && number && <Figure answerId={answer.id} {...number} />}
          <div className="verdict">
            <Stamp answer={answer} />
            <p className={isStopped ? 'why' : undefined}>{answer.reason}</p>
          </div>
        </div>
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
        {!isStopped && !number && shown.result && (
          <ResultViews
            result={shown.result}
            sql={shown.sql}
            second={answer.second}
            name={isApplied ? 'Corrected query' : 'First query'}
            currency={answer.currency}
          />
        )}
        <div className="tools" role="group" aria-label="Keep or share this answer">
          <button
            type="button"
            className="tool"
            onClick={() => {
              void print()
            }}
          >
            Print or save as PDF
          </button>
          {!isStopped && shown.result && shown.result.rows.length > 0 && (
            <button
              type="button"
              className="tool"
              onClick={() => {
                if (shown.result) download('queryproof-result.csv', toCsv(shown.result))
              }}
            >
              Export CSV
            </button>
          )}
          <CopyAnswer text={asText(answer, first)} />
          <CopyLink answerId={answer.id} />
        </div>
        {answer.kind !== 'sql' && !isStopped && (
          <BreakItDown answerId={answer.id} onChoose={actions.breakDown} />
        )}
      </div>
      <Particulars answer={answer} />
      {first.checks.length > 0 && (
        <ChecksTitle checks={first.checks} />
      )}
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
          </p>
        </div>
      </details>
    </>
  )
}

/** How the question was read when no AI was involved, so a wrong reading is easy to spot. */
function ReadAs({ answer }: { answer: Answer }) {
  if (answer.written_by !== 'rules' || !answer.understood) return null
  return (
    <p className="read-as">
      Read as: <strong>{answer.understood.replace(/\.$/, '')}</strong>. No AI was used.
    </p>
  )
}

function ChecksTitle({ checks }: { checks: Check[] }) {
  const wrong = checks.filter((c) => c.state === 'problem' || c.state === 'stopped').length
  const unsure = checks.filter((c) => c.state === 'not_checked').length
  const parts = [
    count(checks.length, 'check'),
    `${String(checks.length - wrong - unsure)} fine`,
    wrong > 0 && count(wrong, 'problem'),
    unsure > 0 && `${String(unsure)} not checked`,
  ]
  return <h3 className="checks-title">{parts.filter(Boolean).join(', ')}</h3>
}

/** Who did what, like the heading of an auditor's sheet. Prewritten sample queries must never
    look as if an AI just wrote them. */
function Particulars({ answer }: { answer: Answer }) {
  return (
    <dl className="particulars">
      <div>
        <dt>Data</dt>
        <dd>{answer.dataset_name}</dd>
      </div>
      <div>
        <dt>Query</dt>
        <dd>{writer(answer)}</dd>
      </div>
      <div>
        <dt>Number</dt>
        <dd>
          {answer.first?.result
            ? 'Worked out by the database, not by an AI'
            : 'None, because the query didn’t run'}
        </dd>
      </div>
    </dl>
  )
}

function writer({ written_by, model }: Answer): string {
  switch (written_by) {
    case 'prewritten':
      return 'Written in advance for the sample shop'
    case 'menu':
      return 'Built from your menu choices, without AI'
    case 'rules':
      return 'Matched to a common question by rules, without AI'
    case 'ai':
      return `An AI wrote it${model === null ? '' : ` (${model})`}`
    case 'person':
      return 'Pasted in to be checked'
  }
}

/** The answer as text for a message, always with its label and its problems. */
function CopyAnswer({ text }: { text: string }) {
  const [copied, setCopied] = useState<'yes' | 'no' | null>(null)
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied('yes')
    } catch {
      setCopied('no')
    }
  }
  return (
    <>
      <button
        type="button"
        className="tool"
        onClick={() => {
          void copy()
        }}
      >
        {copied === 'yes' ? 'Answer copied' : 'Copy answer'}
      </button>
      <span role="status" className={copied === 'no' ? 'tool-note' : 'hidden'}>
        {copied === 'yes' && 'Copied, with its label.'}
        {copied === 'no' && 'Your browser blocked copying. Print it or export it instead.'}
      </span>
    </>
  )
}

function CopyLink({ answerId }: { answerId: string }) {
  const [copied, setCopied] = useState<'yes' | 'no' | null>(null)
  const address = `${location.origin}/answers/${encodeURIComponent(answerId)}`
  async function copy() {
    try {
      await navigator.clipboard.writeText(address)
      setCopied('yes')
    } catch {
      setCopied('no')
    }
  }
  return (
    <>
      <button
        type="button"
        className="tool"
        onClick={() => {
          void copy()
        }}
      >
        {copied === 'yes' ? 'Link copied' : 'Copy link'}
      </button>
      <span role="status" className="tool-note">
        {copied === 'yes' && 'It opens in this browser only. To share the answer, save it as a PDF.'}
        {copied === 'no' && `Your browser blocked copying. The link is ${address}`}
      </span>
    </>
  )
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
