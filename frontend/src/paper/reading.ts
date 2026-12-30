import type { Answer, CheckState, Inspection, Result } from '../api'
import { currencyFor, formatCell, LABEL_WORDS } from '../format'

/** Works out what the paper should show for an answer, in one place. */
export interface Reading {
  /** The query the label judges: the first, or its correction. */
  shown: Inspection
  /** A correction is part of the answer, except for pasted SQL, where the person decides. */
  isApplied: boolean
  number: { right: string; wrong: string | null; isSuggestion: boolean } | null
  secondNumber: string | null
}

export function readAnswer(answer: Answer, first: Inspection): Reading {
  const corrected = first.correction?.inspection ?? null
  const isApplied = corrected !== null && answer.kind !== 'sql'
  const shown = isApplied ? corrected : first

  const mine = single(first.result, first.sql, answer.currency)
  const fixed = corrected && single(corrected.result, corrected.sql, answer.currency)
  let number: Reading['number'] = null
  if (mine !== null && fixed !== null && mine !== fixed) {
    number = { right: fixed, wrong: mine, isSuggestion: !isApplied }
  } else {
    const only = single(shown.result, shown.sql, answer.currency)
    if (only !== null) number = { right: only, wrong: null, isSuggestion: false }
  }

  const second = answer.second && !answer.second.agrees ? answer.second.result : null
  // The second query's column may have no name, so it borrows the first one's.
  const named = second && shown.result ? { ...second, columns: shown.result.columns } : second
  return { shown, isApplied, number, secondNumber: single(named, shown.sql, answer.currency) }
}

/** The one value in a result, when it has just one and it fits in large type. */
function single(result: Result | null, sql: string, currency: string | null): string | null {
  const value = result?.rows.length === 1 && result.rows[0]?.length === 1 ? result.rows[0][0] : null
  if (value === null || value === undefined) return null
  const column = result?.columns[0]?.name ?? ''
  const text = formatCell(value, column, currencyFor(column, sql, currency))
  return text.length <= 24 ? text : null
}

/** The verdict in words, and the mark that goes with it. */
export function verdict(answer: Pick<Answer, 'label' | 'outcome'>): string {
  if (answer.label === null) return 'Which one?'
  if (answer.label === 'cant_answer' && answer.outcome === 'answered') return 'Stopped'
  return LABEL_WORDS[answer.label]
}

export function markFor(label: Answer['label']): CheckState {
  if (label === 'verified' || label === 'checks_passed') return 'fine'
  return label === 'cant_answer' ? 'problem' : 'not_checked'
}
