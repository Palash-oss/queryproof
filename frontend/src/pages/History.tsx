import { getHistory } from '../api'
import { Failure } from '../Failure'
import { formatTime, LABEL_WORDS } from '../format'
import { Mark } from '../paper/Mark'
import { markFor } from '../paper/reading'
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
        <section className="paper">
          <p>
            Nothing asked yet.{' '}
            <Link to="/ask" className="link">
              Ask a question
            </Link>
          </p>
        </section>
      )}
      {history.state === 'ready' && history.value.length > 0 && (
        <ul className="paper history">
          {history.value.map((past) => (
            <li key={past.id}>
              <Link to={`/answers/${encodeURIComponent(past.id)}`}>
                <Mark state={markFor(past.label)} words="" />
                <span className="asked-before">
                  <b>{past.question ?? past.sql?.replace(/\s+/g, ' ') ?? 'Your query'}</b>
                  <small>
                    {past.dataset_name}, {formatTime(past.created_at)}
                  </small>
                </span>
                <i>{past.label === null ? 'Asked back' : LABEL_WORDS[past.label]}</i>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
