import { useEffect, useState, type CSSProperties } from 'react'

// Answers whose red line has already been drawn once.
const drawn = new Set<string>()

interface Props {
  answerId: string
  /** The number to use. */
  right: string
  /** The number the first query gave, when a correction changed it. */
  wrong: string | null
  /** True when the right number comes from a correction nobody has accepted yet. */
  isSuggestion: boolean
}

/** The answer in large type, beside the wrong number struck out in red pencil. */
export function Figure({ answerId, right, wrong, isSuggestion }: Props) {
  const [animate] = useState(() => wrong !== null && !drawn.has(answerId))
  useEffect(() => {
    drawn.add(answerId)
  }, [answerId])

  // The stylesheet uses the length to keep long numbers on one line.
  const size = (text: string) => ({ '--characters': text.length }) as CSSProperties
  return (
    <div className={animate ? 'figure animate' : 'figure'}>
      {wrong !== null && (
        <p className="wrong" style={size(wrong)}>
          <span className="hidden">The first query gave</span> <s>{wrong}</s>
          <svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true">
            <path d="M0 25C22 18 45 25 62 18S88 20 100 13" />
          </svg>
        </p>
      )}
      <p className="right-number" style={size(right)}>
        {wrong !== null && (
          <span className="hidden">
            {isSuggestion ? 'With the suggested correction' : 'The corrected number is'}
          </span>
        )}{' '}
        {right}
      </p>
    </div>
  )
}
