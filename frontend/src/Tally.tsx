interface Props {
  /** How many of `of` get the first kind of mark. */
  got: number
  of: number
  /** What the marked ones are: something good is ticked, something bad is crossed. */
  marks: 'good' | 'bad'
}

/** One small mark for every test, so a score can be counted and not only read. */
export function Tally({ got, of, marks }: Props) {
  if (of > 60) return null
  return (
    <span className="tally" aria-hidden="true">
      {Array.from({ length: of }, (_, i) => {
        const isGood = marks === 'good' ? i < got : i >= got
        return (
          <svg key={i} viewBox="0 0 12 12" className={isGood ? 'good' : 'bad'}>
            <path d={isGood ? 'M2 6.8 4.6 9.8 10 2.4' : 'M2.4 2.4 9.6 9.6M9.6 2.4 2.4 9.6'} />
          </svg>
        )
      })}
    </span>
  )
}
