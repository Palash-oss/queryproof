import { getHistory, type PastAnswer } from '../api'
import { Failure } from '../Failure'
import { formatDay, formatTime, LABEL_WORDS } from '../format'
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
      {history.state === 'ready' &&
        byDay(history.value).map(([day, answers]) => (
          <section key={day} className="day">
            <h2>{day}</h2>
            <ul className="paper history">
              {answers.map((past) => (
                <li key={past.id}>
                  <Link to={`/answers/${encodeURIComponent(past.id)}`}>
                    <Mark state={markFor(past.label)} words="" />
                    <span className="asked-before">
                      <b className={past.question === null ? 'is-sql' : undefined}>
                        {past.question ?? past.sql?.replace(/\s+/g, ' ') ?? 'Your query'}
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
    </div>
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
