import { useState } from 'react'
import { getHistory, type PastAnswer, type TrustLabel } from '../api'
import { Failure } from '../Failure'
import { count, formatDay, formatTime, LABEL_WORDS } from '../format'
import { Mark } from '../paper/Mark'
import { markFor } from '../paper/reading'
import { StampMark } from '../paper/Stamp'
import { Link, usePage } from '../router'
import { useLoad } from '../useLoad'

export function History() {
  usePage('History')
  const history = useLoad('history', getHistory)
  return (
    <div className="page">
      <h1 tabIndex={-1}>History</h1>
      <p className="sub">
        Answers made in this browser. Answers about your own files are deleted with the files.
      </p>
      {history.state === 'loading' && <p role="status">Finding your answers…</p>}
      {history.state === 'failed' && <Failure problem={history.problem} onRetry={history.retry} />}
      {history.state === 'ready' && history.value.length === 0 && (
        <section className="sheet">
          <div className="pad">
            <h2 className="blank">Nothing asked yet.</h2>
            <p>Every answer you get is filed here, with its label and its proof.</p>
            <div className="buttons">
              <Link to="/ask" className="button">
                Ask a question
              </Link>
            </div>
          </div>
        </section>
      )}
      {history.state === 'ready' && history.value.length > 0 && <Answers all={history.value} />}
    </div>
  )
}

const FILTERS: [TrustLabel | null, string][] = [
  [null, 'All'],
  ['verified', LABEL_WORDS.verified],
  ['checks_passed', LABEL_WORDS.checks_passed],
  ['check_this', LABEL_WORDS.check_this],
  ['cant_answer', LABEL_WORDS.cant_answer],
]

const wordsOf = (past: PastAnswer) =>
  past.question ?? past.sql?.replace(/\s+/g, ' ') ?? 'Your query'

function Answers({ all }: { all: PastAnswer[] }) {
  const [text, setText] = useState('')
  const [label, setLabel] = useState<TrustLabel | null>(null)
  const typed = text.trim().toLowerCase()
  const shown = all.filter(
    (past) =>
      (label === null || past.label === label) &&
      `${wordsOf(past)} ${past.dataset_name}`.toLowerCase().includes(typed),
  )
  // Only labels that would find something are offered.
  const offered = FILTERS.filter(([one]) => one === null || all.some((p) => p.label === one))
  return (
    <>
      {all.length > 1 && (
        <div className="history-find">
          <input
            type="search"
            className="field"
            aria-label="Search your answers"
            placeholder="Search"
            value={text}
            onChange={(event) => {
              setText(event.target.value)
            }}
          />
          {offered.length > 2 && (
            <div className="modes" role="group" aria-label="Show only">
              {offered.map(([one, words]) => (
                <button
                  key={words}
                  type="button"
                  aria-pressed={one === label}
                  onClick={() => {
                    setLabel(one)
                  }}
                >
                  {words}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
      <p role="status" className={shown.length === 0 ? 'sub' : 'hidden'}>
        {shown.length === 0 ? 'No answer matches that.' : count(shown.length, 'answer')}
      </p>
{byDay(shown).map(([day, answers]) => (
        <section key={day} className="day">
          <h2>{day}</h2>
          <ul className="paper history">
            {answers.map((past) => (
              <li key={past.id}>
                <Link to={`/answers/${encodeURIComponent(past.id)}`}>
                  <Mark state={markFor(past.label)} words="" />
                  <span className="asked-before">
                    <b className={past.question === null ? 'is-sql' : undefined}>
                      {wordsOf(past)}
                    </b>
                    <small>
                      {past.dataset_name}, {formatTime(past.created_at)}
                    </small>
                  </span>
                  <StampMark
                    label={past.label}
                    words={past.label === null ? 'Asked back' : LABEL_WORDS[past.label]}
                  />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  )
}

/** Newest first already, so answers from one day sit together. */
function byDay(answers: PastAnswer[]): [string, PastAnswer[]][] {
  const days = new Map<string, PastAnswer[]>()
  for (const answer of answers) {
    const day = formatDay(answer.created_at)
    days.set(day, [...(days.get(day) ?? []), answer])
  }
  return [...days]
}
