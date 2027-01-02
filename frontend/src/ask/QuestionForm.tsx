import { useRef, type KeyboardEvent, type SyntheticEvent } from 'react'
import { getQuestions } from '../api'
import { Failure } from '../Failure'
import { SAMPLE_ID, useAsking, useData, useDatasetLoad } from '../workspace'
import { FirstVisit } from './FirstVisit'

/** The "/" key moves focus here. */
export const QUESTION_BOX_ID = 'question'

const plain = (text: string) =>
  text
    .toLowerCase()
    .replace(/[^\p{L}\p{N} ]/gu, '')
    .replace(/\s+/g, ' ')
    .trim()

/** A question in the person's own words, with suggestions for this dataset. */
export function QuestionForm() {
  const { dataset, aiAvailable } = useData()
  const { main, question, setQuestion } = useAsking()
  const suggested = useDatasetLoad('questions', getQuestions)
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLUListElement>(null)

  const all = suggested.state === 'ready' ? suggested.value.map((s) => s.question) : []
  const typed = plain(question)
  const matching = all.filter((q) => plain(q).includes(typed))
  const isOneOfThem = all.some((q) => plain(q) === typed)
  const shown = matching.length > 0 && !isOneOfThem ? matching : all

  function ask(text: string) {
    const trimmed = text.trim()
    if (!dataset || trimmed === '') {
      input.current?.focus()
      return
    }
    // A suggestion typed by hand still counts as that suggestion.
    const known = all.find((q) => plain(q) === plain(trimmed)) ?? trimmed
    setQuestion(known)
    main.start({ dataset_id: dataset.id, question: known }, known)
  }

  function onArrow(event: KeyboardEvent) {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    const stops = [input.current, ...(list.current?.querySelectorAll('button') ?? [])]
    const at = stops.findIndex((stop) => stop === document.activeElement)
    const next = stops[at + (event.key === 'ArrowDown' ? 1 : -1)]
    if (at < 0 || !next) return
    event.preventDefault()
    next.focus()
  }

  return (
    <div className="question-form" onKeyDown={onArrow}>
      <form
        className="bar"
        onSubmit={(event: SyntheticEvent) => {
          event.preventDefault()
          ask(question)
        }}
      >
        <input
          ref={input}
          id={QUESTION_BOX_ID}
          className="box"
          aria-keyshortcuts="/"
          aria-label="Your question"
          placeholder="Ask in your own words"
          autoComplete="off"
          maxLength={500}
          value={question}
          onChange={(event) => {
            setQuestion(event.target.value)
          }}
        />
        <kbd aria-hidden="true" title="Press / to jump here">
          /
        </kbd>
        <button className="button" disabled={!dataset}>
          Ask
        </button>
      </form>
      <div className="rail">
        {dataset?.id === SAMPLE_ID && <FirstVisit />}
        {aiAvailable === false && (
          <div className="note">
            <p>
              No AI is connected right now. Common questions still work in your own words, such as
              totals, averages and counts. So do the suggested questions, Choose from menus and Check
              my SQL.
            </p>
          </div>
        )}
      {suggested.state === 'loading' && (
        <p className="hint questions-wait">Finding questions to suggest…</p>
      )}
      {suggested.state === 'failed' && (
        <Failure problem={suggested.problem} onRetry={suggested.retry} />
      )}
      {suggested.state === 'ready' && all.length === 0 && (
        <p className="hint">No suggestions for this data. Ask your own, or choose from menus.</p>
      )}
      {all.length > 0 && <h2 className="rail-title">Try one of these</h2>}
      <ul className="questions" aria-label="Suggested questions" ref={list}>
        {shown.map((q) => (
          <li key={q}>
            <button
              type="button"
              aria-current={main.run?.title === q ? 'true' : undefined}
              onClick={() => {
                ask(q)
              }}
            >
              {q}
            </button>
          </li>
        ))}
      </ul>
      </div>
    </div>
  )
}
