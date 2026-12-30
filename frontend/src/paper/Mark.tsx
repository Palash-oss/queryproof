import type { CheckState } from '../api'

const CROSS = 'M4.5 5C9.5 9.5 14 14.5 19.5 19.5M19 4.5C14.5 9.5 9.5 14 5 20'
const PATHS: Record<CheckState, string> = {
  fine: 'M3.5 13.5C6 15.5 7.8 17.6 9.3 20 12 13 15.5 8 21 3.5',
  problem: CROSS,
  stopped: CROSS,
  not_checked: 'M7.5 8.5C8 4 16.5 4 16 9c-.3 3-4 3-4 6.5M12 20.2v.1',
}
const WORDS: Record<CheckState, string> = {
  fine: 'Fine',
  problem: 'Problem',
  stopped: 'Stopped',
  not_checked: 'Not checked',
}

/** A hand-drawn tick, cross or question mark, with its name for screen readers.
    Pass no words when the text beside it already says the same. */
export function Mark({ state, words = WORDS[state] }: { state: CheckState; words?: string }) {
  return (
    <svg
      className={`mark ${state}`}
      viewBox="0 0 24 24"
      {...(words === '' ? { 'aria-hidden': true } : { role: 'img', 'aria-label': words })}
    >
      <path d={PATHS[state]} />
    </svg>
  )
}
