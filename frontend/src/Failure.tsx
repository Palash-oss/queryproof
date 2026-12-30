import type { Problem } from './api'

/** Something couldn't be loaded: what happened, what to do, and a way to try again. */
export function Failure({ problem, onRetry }: { problem: Problem; onRetry: () => void }) {
  return (
    <div className="note error" role="alert">
      <p>
        {problem.message} {problem.fix}
      </p>
      <button type="button" className="link" onClick={onRetry}>
        Try again
      </button>
    </div>
  )
}
