import { useAnswer } from './useAnswer'
import { WorkingPaper } from './WorkingPaper'

const SAMPLE_SHOP = { id: 'sample', name: 'Sample shop' }
const SUGGESTED_QUESTION = 'What are our total sales?'

export function App() {
  const { question, outcome, ask } = useAnswer(SAMPLE_SHOP.id, SUGGESTED_QUESTION)

  return (
    <>
      <header className="top">
        <span className="brand">QueryProof</span>
        <nav aria-label="Main">
          <a href="/" aria-current="page">
            Ask
          </a>
        </nav>
        <span className="dataset">{SAMPLE_SHOP.name}</span>
      </header>
      <main className="ask">
        <div>
          <h1>What do you want to know?</h1>
          <ul className="questions" aria-label="Suggested questions">
            <li>
              <button
                type="button"
                onClick={() => {
                  ask(SUGGESTED_QUESTION)
                }}
              >
                {SUGGESTED_QUESTION}
              </button>
            </li>
          </ul>
        </div>
        <WorkingPaper
          question={question}
          outcome={outcome}
          onRetry={() => {
            ask(question)
          }}
        />
      </main>
    </>
  )
}
