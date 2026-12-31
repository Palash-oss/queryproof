import { Tally } from '../Tally'
import type { Score } from './benchmark'

/** Scores where a high number is bad news. */
const isBad = (words: string) => /false alarms|were wrong/.test(words)

/** Each score in large type, with one mark for every test behind it. */
export function ScoreSheet({ scores }: { scores: Score[] }) {
  return (
    <div className="scores">
      {scores.map((score) => (
        <div key={score.words}>
          <b>
            {score.got} of {score.of}
          </b>
          {score.words}
          <Tally got={score.got} of={score.of} marks={isBad(score.words) ? 'bad' : 'good'} />
        </div>
      ))}
    </div>
  )
}
