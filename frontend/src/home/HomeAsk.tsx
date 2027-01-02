import { useEffect, useState, type SyntheticEvent } from 'react'
import { useAsk } from '../ask/useAsk'
import { SAMPLE_ID, useData } from '../workspace'

const FIRST = 'What are our total sales?'
const TRY = ['Which city sold the most?', 'What was our profit?']

/** The question box on the first screen, so that nobody has to find the Ask page first. */
export function HomeAsk() {
  const { dataset } = useData()
  const ask = useAsk()
  const [text, setText] = useState('')
  // Asked before the data had loaded, so it waits for it.
  const [waiting, setWaiting] = useState('')
  useEffect(() => {
    if (dataset && waiting !== '') ask(waiting)
  }, [ask, dataset, waiting])
  const isSample = dataset === null || dataset.id === SAMPLE_ID
  return (
    <div className="home-ask">
      <form
        className="bar"
        onSubmit={(event: SyntheticEvent) => {
          event.preventDefault()
          setWaiting(text.trim() === '' && isSample ? FIRST : text.trim())
        }}
      >
        <input
          className="box"
          aria-label={isSample ? 'Ask the sample shop' : `Ask about ${dataset.name}`}
          placeholder={isSample ? FIRST : 'Ask about your files'}
          autoComplete="off"
          maxLength={500}
          value={text}
          onChange={(event) => {
            setText(event.target.value)
          }}
        />
        <button className="button">
          {waiting === '' ? 'Ask' : 'Asking…'}
        </button>
      </form>
      {isSample && (
        <ul aria-label="Questions to try">
          {TRY.map((question) => (
            <li key={question}>
              <button
                type="button"
                className="link"
                onClick={() => {
                  setWaiting(question)
                }}
              >
                {question}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
