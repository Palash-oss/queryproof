import { getAnswer, type Answer } from '../api'
import { OWN_QUERY, usePaperActions } from '../ask/usePaperActions'
import { Failure } from '../Failure'
import { formatTime } from '../format'
import { WorkingPaper } from '../paper/WorkingPaper'
import { Link, navigate, usePage } from '../router'
import { useLoad } from '../useLoad'
import type { Run } from '../useRun'

/** An earlier answer, exactly as it was. */
export function SavedAnswer({ id }: { id: string }) {
  usePage('Earlier answer')
  const loaded = useLoad(id, (signal) => getAnswer(id, signal))
  return (
    <div className="page">
      <h1 tabIndex={-1}>Earlier answer</h1>
      {loaded.state === 'loading' && (
        <p className="sub" role="status">
          Opening the answer…
        </p>
      )}
      {loaded.state === 'failed' && (
        <>
          <p className="sub">
            <Link to="/history" className="link">
              Back to History
            </Link>
          </p>
          <Failure problem={loaded.problem} onRetry={loaded.retry} />
        </>
      )}
      {loaded.state === 'ready' && <Saved answer={loaded.value} />}
    </div>
  )
}

function Saved({ answer }: { answer: Answer }) {
  const run: Run = {
    request: { dataset_id: answer.dataset_id, question: answer.question ?? '' },
    title: answer.question ?? OWN_QUERY,
    steps: [],
    checks: [],
    answer,
    problem: null,
  }
  const actions = usePaperActions(run.request)
  return (
    <>
      <p className="sub">
        About {answer.dataset_name}, on {formatTime(answer.created_at)}.{' '}
        <Link to="/history" className="link">
          Back to History
        </Link>
      </p>
      <WorkingPaper
        run={run}
        empty=""
        onRetry={() => undefined}
        actions={{
          ...actions,
          choose: (choice) => {
            actions.choose(choice)
            navigate('/ask')
          },
        }}
      />
    </>
  )
}
