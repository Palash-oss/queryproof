import { Fragment } from 'react'

const TOKENS =
  /(--[^\n]*)|('(?:[^']|'')*')|\b(\d+(?:\.\d+)?)\b|\b(select|from|where|join|left|right|full|inner|outer|cross|on|using|group|by|order|having|limit|offset|as|and|or|not|in|is|null|sum|avg|count|min|max|distinct|desc|asc|with|union|all|case|when|then|else|end|between|like|ilike|exists|over|partition|cast|coalesce|round)\b/gi
const NAMES = ['comment', 'string', 'number', 'keyword'] as const

/** SQL to read, coloured like the editor. */
export function Sql({ text }: { text: string }) {
  const pieces = []
  let at = 0
  for (const match of text.matchAll(TOKENS)) {
    const groups: (string | undefined)[] = match.slice(1)
    const kind = NAMES[groups.findIndex((group) => group !== undefined)]
    pieces.push(<Fragment key={at}>{text.slice(at, match.index)}</Fragment>)
    pieces.push(
      <span key={`${String(match.index)}t`} className={`sql-${kind ?? ''}`}>
        {match[0]}
      </span>,
    )
    at = match.index + match[0].length
  }
  pieces.push(text.slice(at))
  return (
    <pre tabIndex={0}>
      <code>{pieces}</code>
    </pre>
  )
}

