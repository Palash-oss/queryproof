import { Fragment } from 'react'

/** A finding's sentence, with the counts behind a problem underlined in red pencil. */
export function Finding({ text, counts }: { text: string; counts: Record<string, number> }) {
  return splitCounts(text, Object.values(counts)).map((piece, i) =>
    piece.isCount ? <em key={i}>{piece.text}</em> : <Fragment key={i}>{piece.text}</Fragment>,
  )
}

function splitCounts(text: string, counts: number[]): { text: string; isCount: boolean }[] {
  // "218 orders became 437 rows": the 437 is what went wrong, so only that is marked.
  const became = /became [\d,]+ rows?/.exec(text)
  const found = became
    ? [became]
    : [...text.matchAll(/(?<![\d.,-])\d[\d,]*(?![\d.-])(?! (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d)(?: [\p{L}_]+)?/gu)].filter((match) =>
        counts.includes(Number.parseInt(match[0].replaceAll(',', ''), 10)),
      )
  const pieces: { text: string; isCount: boolean }[] = []
  let at = 0
  for (const match of found) {
    pieces.push({ text: text.slice(at, match.index), isCount: false })
    pieces.push({ text: match[0], isCount: true })
    at = match.index + match[0].length
  }
  pieces.push({ text: text.slice(at), isCount: false })
  return pieces
}
