import type { Answer, Inspection } from '../api'
import { count, currencyFor, formatCell } from '../format'
import { readAnswer, verdict } from './reading'

const MOST_ROWS = 10

/** An answer as plain text to paste in a message. The label and every problem always go with the
    number, so that it can't be passed on without them. */
export function asText(answer: Answer, first: Inspection): string {
  const { shown, number } = readAnswer(answer, first)
  const result = answer.label === 'cant_answer' ? null : shown.result
  const lines = [answer.question ?? 'A query that was pasted in']
  if (number && result) {
    lines.push(number.right)
  } else if (result) {
    lines.push(
      ...result.rows.slice(0, MOST_ROWS).map((row) =>
        row
          .map((cell, i) => {
            const name = result.columns[i]?.name ?? ''
            return formatCell(cell, name, currencyFor(name, shown.sql, answer.currency))
          })
          .join(', '),
      ),
    )
    const more = result.rows.length - MOST_ROWS
    if (more > 0) lines.push(`and ${count(more, 'more row')}`)
  }
  lines.push('', `${verdict(answer)}. ${answer.reason}`)
  const problems = first.checks.filter((check) => check.state !== 'fine')
  if (problems.length > 0) {
    const isFixed = shown !== first && answer.label === 'verified'
    lines.push('', isFixed ? 'Found in the first query, and corrected:' : 'Found by the checks:')
    lines.push(...problems.map((check) => `- ${check.finding}`))
  }
  lines.push('', `Data: ${answer.dataset_name}. Checked by QueryProof.`)
  return lines.join('\n')
}
