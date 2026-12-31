import { getBenchmark } from '../api'
import { readBenchmark } from '../pages/benchmark'
import { ScoreSheet } from '../pages/ScoreSheet'
import { Link } from '../router'
import { useLoad } from '../useLoad'

/** The published benchmark in short, with what it doesn't prove. Nothing is shown until it has run. */
export function Score() {
  const loaded = useLoad('benchmark', getBenchmark)
  const run = loaded.state === 'ready' ? readBenchmark(loaded.value) : null
  if (!run) return null
  const find = (words: string) => run.scores.find((score) => score.words === words)
  const shown = [
    find('planted mistakes caught'),
    find('false alarms on correct queries'),
    find('questions correctly refused'),
  ].filter((score) => score !== undefined)
  const checked = find('questions right, with checking')
  const unchecked = find('questions right, without checking')
  return (
    <section className="score-band" aria-labelledby="score">
      <div className="section-head">
        <h2 id="score">How often it&apos;s right, and when it isn&apos;t</h2>
        <p>We planted mistakes on purpose, ran every check, and kept the score.</p>
      </div>
      <ScoreSheet scores={shown} />
      <div className="limits">
        <h3>What this doesn&apos;t prove</h3>
        <ul>
          {run.written_by !== null && <li>Who wrote the tests: {run.written_by}.</li>}
          {checked && unchecked && (
            <li>
              Out of {checked.of} plain questions, {unchecked.got} were right without checking and{' '}
              {checked.got} with it.
              {checked.got === unchecked.got &&
                ' On questions this simple, checking didn’t change the score.'}
            </li>
          )}
          <li>Two queries can make the same mistake, so even Verified isn&apos;t proof.</li>
        </ul>
        <Link to="/test#benchmark" className="link">
          See every miss
        </Link>
      </div>
    </section>
  )
}
