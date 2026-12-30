import { useRef, type KeyboardEvent, type SyntheticEvent } from 'react'
import { getQuestions } from '../api'
import { Failure } from '../Failure'
import { useDatasetLoad, useWorkspace } from '../workspace'

const plain = (text: string) =>
  text
    .toLowerCase()
    .replace(/[^\p{L}\p{N} ]/gu, '')
    .replace(/\s+/g, ' ')
    .trim()

/** A question in the person's own words, with suggestions for this dataset. */
export function QuestionForm() {
  const { dataset, main, question, setQuestion, aiAvailable } = useWorkspace()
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
    <div onKeyDown={onArrow}>
      <form
        onSubmit={(event: SyntheticEvent) => {
          event.preventDefault()
          ask(question)
        }}
      >
        <input
          ref={input}
          className="box"
          aria-label="Your question"
          placeholder="Ask in your own words"
          autoComplete="off"
          maxLength={500}
          value={question}
          onChange={(event) => {
            setQuestion(event.target.value)
          }}
        />
        <button className="button full" disabled={!dataset}>
          Ask
        </button>
      </form>
      {aiAvailable === false && (
        <div className="note">
          <p>
            No AI is connected to this site right now, so it can&apos;t answer questions in your own
            words. The suggested questions, Choose from menus and Check my SQL all work.
          </p>
        </div>
      )}
      {suggested.state === 'loading' && <p className="hint">Finding questions to suggest…</p>}
      {suggested.state === 'failed' && (
        <Failure problem={suggested.problem} onRetry={suggested.retry} />
      )}
      {suggested.state === 'ready' && all.length === 0 && (
        <p className="hint">No suggestions for this data. Ask your own, or choose from menus.</p>
      )}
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
  )
}
