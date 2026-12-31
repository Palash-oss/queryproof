import type { ColumnType } from './api'
import { TYPE_WORDS } from './format'

const SIGNS: Record<ColumnType, string> = {
  text: 'Aa',
  number: '12',
  date: 'd/m',
  yes_no: 'y/n',
}

/** What a column holds: a small mark, and the word for it. */
export function TypeMark({ type, short = false }: { type: ColumnType; short?: boolean }) {
  return (
    <span className={`type ${type}`}>
      <i aria-hidden="true">{SIGNS[type]}</i>
      <span className={short ? 'hidden' : undefined}>{TYPE_WORDS[type]}</span>
    </span>
  )
}
