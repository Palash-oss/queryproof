import { useEffect, useId, useRef, useState, type SyntheticEvent } from 'react'
import { getAiMessage, getBenchmark, practiceFileUrl } from '../api'
import { useCheckSql } from '../ask/usePaperActions'
import { AddFilesButton, PasteButton } from '../data/AddData'
import { Failure } from '../Failure'
import { formatTime } from '../format'
import { Mark } from '../paper/Mark'
import { readAnswer } from '../paper/reading'
import { Sql } from '../paper/Sql'
import { usePage } from '../router'
import { useLoad } from '../useLoad'
import { HOME_QUESTION, SAMPLE_ID, useDatasetLoad, useHomeAnswer, useWorkspace } from '../workspace'
import { readBenchmark } from './benchmark'
import { ScoreSheet } from './ScoreSheet'
import { NeedsDataset } from './NeedsDataset'
import { TRICKS } from './tricks'

const PRACTICE_FILES = ['practice_orders.csv', 'practice_payments.csv']

export function TestIt() {
  usePage('Test it')
  return (
    <div className="page test">
      <h1 tabIndex={-1}>Test it yourself</h1>
      <p className="sub">
        Don&apos;t take our word for it. Try to get a wrong number past it, in any of these ways.
      </p>
      <Tricks />
      <OwnAi />
      <OwnFile />
      <Benchmark />
    </div>
  )
}

function Tricks() {
  const { home } = useHomeAnswer()
  const check = useCheckSql()
  // The real total, only when an answer made on this visit worked it out and was Verified.
  const answer = home.run?.answer
  const total =
    answer?.label === 'verified' && answer.first
      ? readAnswer(answer, answer.first).number?.right
      : undefined
  return (
    <section className="paper">
      <h2>Trick it with one click</h2>
      <p>
        {total !== undefined && (
          <>
            The sample shop&apos;s real total is <b>{total}</b>.{' '}
          </>
        )}
        Each button runs a query with a mistake in it on the sample shop.
      </p>
      <div className="tricks">
        {TRICKS.map((trick) => (
          <button
            key={trick.name}
            type="button"
            onClick={() => {
              check(trick.sql, SAMPLE_ID)
            }}
          >
            <b>{trick.name}</b>
            <span>{trick.what}</span>
            <code aria-hidden="true">{trick.sql.split('\n').slice(0, 3).join('\n')}</code>
          </button>
        ))}
      </div>
    </section>
  )
}

function OwnAi() {
  const { dataset } = useWorkspace()
  return (
    <section className="paper">
      <h2>Test the AI you already use</h2>
      <p>No key needed. Your question and column names go in the message. Your rows don&apos;t.</p>
      <NeedsDataset>
        {dataset && (
          <div className="duo">
            <MessageForAi isSample={dataset.id === SAMPLE_ID} />
            <SqlFromAi datasetId={dataset.id} />
          </div>
        )}
      </NeedsDataset>
    </section>
  )
}

function MessageForAi({ isSample }: { isSample: boolean }) {
  const [question, setQuestion] = useState('')
  const [settled, setSettled] = useState('')
  const [copied, setCopied] = useState<'yes' | 'no' | null>(null)
  const area = useRef<HTMLTextAreaElement>(null)
  const id = useId()

  useEffect(() => {
    const timer = setTimeout(() => {
      setSettled(question.trim())
    }, 300)
    return () => {
      clearTimeout(timer)
    }
  }, [question])

  const asked = settled || HOME_QUESTION
  const message = useDatasetLoad(JSON.stringify(['ai-message', asked]), (datasetId, signal) =>
    getAiMessage(datasetId, asked, signal),
  )
  const isReady = message.state === 'ready' && question.trim() === settled

  async function copy() {
    if (message.state !== 'ready') return
    try {
      await navigator.clipboard.writeText(message.value.message)
      setCopied('yes')
    } catch {
      area.current?.select()
      setCopied('no')
    }
  }

  return (
    <div>
      <label htmlFor={id}>Your question about {isSample ? 'the sample shop' : 'your files'}</label>
      <input
        id={id}
        className="box"
        placeholder={HOME_QUESTION}
        maxLength={500}
        value={question}
        onChange={(event) => {
          setQuestion(event.target.value)
          setCopied(null)
        }}
      />
      {message.state === 'failed' ? (
        <Failure problem={message.problem} onRetry={message.retry} />
      ) : (
        <textarea
          ref={area}
          className="box area"
          aria-label="Message for your AI"
          readOnly
          value={message.state === 'ready' ? message.value.message : 'Writing the message…'}
        />
      )}
      <button
        type="button"
        className="button"
        disabled={!isReady}
        onClick={() => {
          void copy()
        }}
      >
        {copied === 'yes'
          ? 'Copied. Now paste it into your AI'
          : 'Copy message for ChatGPT, Claude or Gemini'}
      </button>
      <p role="status" className={copied === 'no' ? 'meta' : 'hidden'}>
        {copied === 'no' && 'Your browser blocked copying. The message is selected, so copy it now.'}
        {copied === 'yes' && 'Copied.'}
      </p>
    </div>
  )
}

function SqlFromAi({ datasetId }: { datasetId: string }) {
  const check = useCheckSql()
  const [sql, setSql] = useState('')
  const [isEmpty, setIsEmpty] = useState(false)
  const id = useId()

  function submit(event: SyntheticEvent) {
    event.preventDefault()
    setIsEmpty(sql.trim() === '')
    if (sql.trim() !== '') check(sql, datasetId)
  }

  return (
    <form onSubmit={submit}>
      <label htmlFor={id}>Then paste its SQL here</label>
      <textarea
        id={id}
        className="box area tall"
        spellCheck={false}
        placeholder="SELECT …"
        value={sql}
        onChange={(event) => {
          setSql(event.target.value)
        }}
      />
      <button className="button">Check its answer</button>
      {isEmpty && sql.trim() === '' && (
        <p className="field-problem" role="alert">
          Paste the SQL your AI gave you first.
        </p>
      )}
    </form>
  )
}

function OwnFile() {
  const { openPractice, busy } = useWorkspace()
  return (
    <section className="paper">
      <h2>Test it on your own file</h2>
      <p>
        Use any CSV you know well, or start with our two practice files. We hid mistakes in them.
      </p>
      <div className="buttons">
        <AddFilesButton words="Choose my CSV" />
        <PasteButton words="Paste from Excel or Sheets" />
        <button
          type="button"
          className="button quiet"
          disabled={busy !== null}
          onClick={openPractice}
        >
          Open the practice files
        </button>
      </div>
      <p className="downloads">
        Or download them:{' '}
        {PRACTICE_FILES.map((name) => (
          <a key={name} className="link" href={practiceFileUrl(name)} download={name}>
            {name}
          </a>
        ))}
      </p>
      <details className="key">
        <summary>What it should find in the practice files</summary>
        <ul>
          <li>
            The real total is <b>10,000</b>. Joining payments makes it 12,000.
          </li>
          <li>Orders 1 and 4 were paid in two parts, so they get counted twice.</li>
          <li>Orders 7 and 10 have no payment, so they disappear.</li>
          <li>Order 7 has no amount.</li>
          <li>“Mumbai” is also written as “mumbai”.</li>
          <li>One payment belongs to order 99, which doesn&apos;t exist.</li>
        </ul>
      </details>
    </section>
  )
}

function Benchmark() {
  const loaded = useLoad('benchmark', getBenchmark)
  const isLoading = loaded.state === 'loading'
  const section = useRef<HTMLElement>(null)
  // A link straight to the results waits until they are there to be scrolled to.
  useEffect(() => {
    if (!isLoading && location.hash === '#benchmark') section.current?.scrollIntoView()
  }, [isLoading])
  let body
  if (loaded.state === 'loading') {
    body = <p role="status">Getting the results…</p>
  } else if (loaded.state === 'failed') {
    body =
      loaded.problem.code === 'no_benchmark' ? (
        <section className="paper">
          <p>
            <b>Not run yet.</b> The results will be here once the benchmark has been run, with every
            miss.
          </p>
        </section>
      ) : (
        <Failure problem={loaded.problem} onRetry={loaded.retry} />
      )
  } else {
    body = <Results body={loaded.value} />
  }
  return (
    <section aria-labelledby="benchmark" ref={section}>
      <h2 className="benchmark-title" id="benchmark">
        Every test we run on it
      </h2>
      <p className="sub">
        Wrong queries planted on purpose, and correct ones that shouldn&apos;t be flagged.
      </p>
      {body}
    </section>
  )
}

function Results({ body }: { body: unknown }) {
  const run = readBenchmark(body)
  if (!run) return <p>The results couldn&apos;t be read, so none are shown.</p>
  const about = [
    run.created_at !== null && `Run on ${formatTime(run.created_at)}`,
    run.model !== null && `with ${run.model}`,
    run.commit !== null && `at version ${run.commit.slice(0, 7)}`,
  ].filter(Boolean)
  return (
    <>
      <ScoreSheet scores={run.scores} />
      {run.written_by !== null && <p>Who wrote these tests: {run.written_by}.</p>}
      {about.length > 0 && (
        <p className="meta">{about.join(' ')}. Fixes made since then aren&apos;t counted.</p>
      )}
      <h3 className="misses-title">Every miss</h3>
      {run.misses.length === 0 ? (
        <p>There were no misses in this run.</p>
      ) : (
        <ul className="misses">
          {run.misses.map((miss, i) => (
            <li key={i}>
              <Mark state="problem" words="Miss" />
              <p>
                <b>{sentence(miss.name)}</b> <span>{miss.what}</span>
              </p>
              {miss.sql !== null && (
                <details>
                  <summary>Show the SQL</summary>
                  <Sql text={miss.sql} />
                </details>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)
