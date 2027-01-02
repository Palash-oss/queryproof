import { usePaperActions } from '../ask/usePaperActions'
import { AddFilesButton } from '../data/AddData'
import { Catches } from '../home/Catches'
import { Coins } from '../home/Coins'
import { HomeAsk } from '../home/HomeAsk'
import { OneOrder } from '../home/OneOrder'
import { Score } from '../home/Score'
import { StampMark } from '../paper/Stamp'
import { WorkingPaper } from '../paper/WorkingPaper'
import { Link, usePage } from '../router'
import { useHomeAnswer } from '../workspace'

const PEOPLE = [
  {
    who: 'You need a number, not SQL',
    text: 'You run a shop or a team, and your data is in Excel exports. Ask in your own words, or fill in a sentence from menus.',
    to: '/ask',
    words: 'Ask the sample shop',
  },
  {
    who: 'An AI already wrote your SQL',
    text: 'Paste it in. You see what it counted twice or left out, the rows that prove it, and a corrected query when one is safe.',
    to: '/ask?mode=sql',
    words: 'Check a query',
  },
  {
    who: 'You don’t believe any of this',
    text: 'Good. Run six wrong queries with one click each. One of them gets past the checks, and we say which.',
    to: '/test',
    words: 'Try to trick it',
  },
] as const

const STEPS = [
  ['Add your data', 'Drop in a CSV or paste cells from Excel. The sample shop is already open.'],
  ['Ask, choose or paste', 'Ask in words, build a question from menus, or paste SQL from any AI.'],
  ['Read the stamp', 'It says whether to use the number, and shows the rows behind any problem.'],
] as const

const STAMPS = [
  ['verified', 'Verified', 'Every check is fine, and two separate queries agree.'],
  ['check_this', 'Check this', 'There’s an answer, and a reason to be careful with it.'],
  ['cant_answer', "Can't answer", 'Your data doesn’t contain it, so there’s no guess.'],
] as const

export function Home() {
  usePage('')
  const { home, startHome } = useHomeAnswer()
  const actions = usePaperActions(home.run?.request ?? null)

  return (
    <div className="home">
      <section className="hero">
        <div className="pitch">
          <h1 tabIndex={-1}>
            Catch the <span className="red-line">wrong number</span> before you use it.
          </h1>
          <p className="lead">
            Ask a question about your spreadsheets, or paste SQL from ChatGPT. QueryProof works out
            the number, checks how it was made, and shows you the rows that prove it.
          </p>
          <HomeAsk />
          <div className="buttons">
            <AddFilesButton words="Use my own CSV" quiet />
            <Link to="/test" className="link">
              Try to trick it
            </Link>
          </div>
          <p className="no-account">No account. Files are deleted after 24 hours.</p>
        </div>
        <OneOrder />
      </section>

      <Catches />

      <section className="bleed manila-band">
        <div>
          <div className="section-head">
            <h2>Who it&apos;s for</h2>
          </div>
          <div className="people">
            {PEOPLE.map((p) => (
              <div key={p.to}>
                <h3>{p.who}</h3>
                <p>{p.text}</p>
                <Link to={p.to} className="link">
                  {p.words}
                </Link>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="live" aria-labelledby="live">
        <div className="live-side">
          <h2 id="live">Every answer shows its working</h2>
          <p>
            This is a live answer, made when you opened the page. Yours will look the same.
          </p>
          <h3>How to use it</h3>
          <ol className="how">
            {STEPS.map(([title, text]) => (
              <li key={title}>
                <b>{title}</b>
                <p>{text}</p>
              </li>
            ))}
          </ol>
          <h3>What the stamps mean</h3>
          <ul className="outcomes">
            {STAMPS.map(([label, words, text]) => (
              <li key={label}>
                <StampMark label={label} words={words} />
                <p>{text}</p>
              </li>
            ))}
          </ul>
        </div>
        <WorkingPaper
          run={home.run}
          empty="Opening the sample shop…"
          onRetry={startHome}
          actions={actions}
        />
      </section>

      <Score />

      <section className="bleed closing">
        <div>
          <h2>Try it on a number you already trust.</h2>
          <p>Use a CSV you know well and see if it agrees with you.</p>
          <div className="buttons">
            <AddFilesButton words="Choose my CSV" />
            <Link to="/ask" className="button quiet">
              Ask the sample shop
            </Link>
          </div>
          <Coins />
        </div>
      </section>
    </div>
  )
}
