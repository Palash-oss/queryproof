import { Link } from '../router'
import { useData } from '../workspace'

const FOOT = [
  ['/ask', 'Ask a question'],
  ['/data', 'Add your files'],
  ['/definitions', 'Say what words mean'],
  ['/test', 'Try to trick it'],
  ['/history', 'Earlier answers'],
  ['/privacy', 'Privacy'],
] as const

export function Footer() {
  const { buildCommit } = useData()
  return (
    <footer className="foot">
      <div className="foot-row">
        <p>
          <strong>QueryProof</strong> checks numbers before you use them.
        </p>
        <ul>
          {FOOT.map(([to, words]) => (
            <li key={to}>
              <Link to={to}>{words}</Link>
            </li>
          ))}
        </ul>
        <p className="foot-small">
          The AI never writes the number. The database works it out, and our checks decide how far to
          trust it. They can still miss things.
          {buildCommit !== null && ` Version ${buildCommit.slice(0, 7)}.`}
        </p>
      </div>
    </footer>
  )
}
