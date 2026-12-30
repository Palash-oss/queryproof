import { usePaperActions } from '../ask/usePaperActions'
import { AddFilesButton } from '../data/AddData'
import { WorkingPaper } from '../paper/WorkingPaper'
import { Link, usePage } from '../router'
import { useHomeAnswer } from '../workspace'

const STEPS = [
  [
    'Add your data',
    'Drop in a CSV or paste cells from Excel. The sample shop is already open.',
  ],
  [
    'Ask, choose or paste',
    'Ask in words, build a question from menus, or paste SQL from any AI.',
  ],
  [
    'Read the label',
    'It tells you whether to use the number, and shows the rows behind any problem.',
  ],
] as const

export function Home() {
  usePage('')
  const { home, startHome } = useHomeAnswer()
  const actions = usePaperActions(home.run?.request ?? null)

  return (
    <>
      <section className="hero">
        <div className="pitch">
          <h1 tabIndex={-1}>AI can run the query and still get the number wrong.</h1>
          <p className="lead">
            QueryProof answers questions about your data, checks its own work, and shows you the rows
            that prove it.
          </p>
          <div className="buttons">
            <Link to="/test" className="button">
              Test it in one minute
            </Link>
            <AddFilesButton words="Use my own CSV" quiet />
          </div>
        </div>
        <WorkingPaper
          run={home.run}
          empty="Opening the sample shop…"
          onRetry={startHome}
          actions={actions}
        />
      </section>
      <section className="how">
        <h2>How to use it</h2>
        <ol>
          {STEPS.map(([title, text]) => (
            <li key={title}>
              <h3>{title}</h3>
              <p>{text}</p>
            </li>
          ))}
        </ol>
      </section>
      <section className="outcomes" aria-label="What the labels mean">
        <div>
          <h2 className="is-green">Verified</h2>
          <p>Two separate queries agree and nothing looks wrong.</p>
        </div>
        <div>
          <h2 className="is-amber">Check this</h2>
          <p>There&apos;s an answer, and a reason to be careful with it.</p>
        </div>
        <div>
          <h2 className="is-red">Can&apos;t answer</h2>
          <p>Your data doesn&apos;t contain it, so there&apos;s no guess.</p>
        </div>
      </section>
    </>
  )
}
