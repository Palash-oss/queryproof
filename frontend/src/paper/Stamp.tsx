import type { Answer } from '../api'
import { verdict } from './reading'

const RULES: Record<string, string> = {
  Verified: 'Every check is fine, and a second query written separately gives the same result.',
  'Checks passed': 'Every check is fine. There was no second query to compare with.',
  'Check this': 'Something may be wrong, or the two queries disagree. Read why before you use it.',
  "Can't answer": "The data doesn't hold the answer, so there is no guess.",
  Stopped: "The query wasn't allowed, or the database couldn't run it.",
}

/** The trust label as a rubber stamp, and what it takes to earn it. */
export function Stamp({ answer }: { answer: Pick<Answer, 'label' | 'outcome'> }) {
  const words = verdict(answer)
  return (
    <details className="stamp-box">
      <summary title="What this label means">
        <StampMark label={answer.label} words={words} />
        <span className="hidden">What this label means</span>
      </summary>
      <p>{RULES[words] ?? ''}</p>
    </details>
  )
}

export function StampMark({ label, words }: { label: Answer['label']; words: string }) {
  return (
    <span className={`stamp ${label ?? ''}`}>
      <b>{words}</b>
    </span>
  )
}
