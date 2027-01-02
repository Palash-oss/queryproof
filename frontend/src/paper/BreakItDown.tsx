import { getBreakdowns, type Breakdown } from '../api'
import { useLoad } from '../useLoad'

interface Props {
  answerId: string
  onChoose: (split: Breakdown) => void
}

/** What to ask next: the same number, split. Shows nothing when no split is certain to fit. */
export function BreakItDown({ answerId, onChoose }: Props) {
  const loaded = useLoad(`breakdowns ${answerId}`, (signal) => getBreakdowns(answerId, signal))
  if (loaded.state !== 'ready' || loaded.value.length === 0) return null
  return (
    <div className="break-down" role="group" aria-label="Break it down">
      <span aria-hidden="true">Break it down</span>
      {loaded.value.map((split) => (
        <button
          key={split.words}
          type="button"
          onClick={() => {
            onChoose(split)
          }}
        >
          {split.words}
        </button>
      ))}
    </div>
  )
}
