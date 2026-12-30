import { useId, useRef, type ReactNode } from 'react'
import type { Run } from '../useRun'
import { AnswerBody } from './AnswerBody'
import { CheckLine } from './CheckLine'
import { Mark } from './Mark'
import { readAnswer, verdict } from './reading'

export interface PaperActions {
  /** Puts SQL in the editor and checks it. */
  useSql: (sql: string) => void
  /** Puts SQL in the editor without running it. */
  editSql: (sql: string) => void
  /** Answers "Best by what?". */
  choose: (choice: string) => void
}

interface Props {
  run: Run | null
  /** One sentence on what to do when there is no answer yet. */
  empty: string
  onRetry: () => void
  actions: PaperActions
}

/** The sheet that shows one answer, its checks and its evidence, from the first step on. */
export function WorkingPaper({ run, empty, onRetry, actions }: Props) {
  const headingId = useId()
  const heading = useRef<HTMLHeadingElement>(null)

  if (!run) {
    return (
      <section className="sheet" aria-label="Working paper">
        <div className="pad">
          <h2 className="blank">{empty}</h2>
        </div>
      </section>
    )
  }

  /** The button that was pressed disappears, so focus moves to the paper instead of being lost. */
  const thenFocus = (act: () => void) => () => {
    heading.current?.focus()
    act()
  }
  const { answer, problem, steps, checks } = run
  const step = steps.at(-1) ?? ''

  let body: ReactNode
  if (problem) {
    body = (
      <div className="pad">
        <p className="why">{problem.message}</p>
        <p className="asked">{problem.fix}</p>
        <button type="button" className="button" onClick={thenFocus(onRetry)}>
          Try again
        </button>
      </div>
    )
  } else if (answer) {
    body = (
      <AnswerBody
        key={answer.id}
        answer={answer}
        actions={{
          ...actions,
          choose: (choice) => {
            thenFocus(() => {
              actions.choose(choice)
            })()
          },
        }}
      />
    )
  } else {
    body = (
      <>
        <div className="pad">
          <p className="wait">{step}…</p>
        </div>
        <ul className="lines">
          {steps.slice(0, -1).map((done, i) => (
            <li key={i} className="fine step">
              <span>
                <Mark state="fine" words="Done" />
              </span>
              <p>{done}</p>
            </li>
          ))}
          {checks.map((check, i) => (
            <CheckLine key={`${check.id}${String(i)}`} {...check} evidence={null} />
          ))}
        </ul>
      </>
    )
  }

  return (
    <section className="sheet" aria-labelledby={headingId} aria-busy={!answer && !problem}>
      <div className="pad pad-title">
        <h2 className="asked" id={headingId} ref={heading} tabIndex={-1}>
          {run.title}
        </h2>
      </div>
      <p className="hidden" role="status">
        {announcement(run, step)}
      </p>
      {body}
    </section>
  )
}

/** What a screen reader hears: each step, then the number, the label and the reason. */
function announcement({ answer, problem }: Run, step: string): string {
  if (problem) return `${problem.message} ${problem.fix}`
  if (!answer) return step
  if (answer.outcome === 'unclear') return answer.ask ?? answer.reason
  const number = answer.first && readAnswer(answer, answer.first).number?.right
  return [number, verdict(answer), answer.reason].filter(Boolean).join('. ')
}
