import { useEffect, useRef } from 'react'
import { MenuForm } from '../ask/MenuForm'
import { QuestionForm } from '../ask/QuestionForm'
import { SqlForm } from '../ask/SqlForm'
import { usePaperActions } from '../ask/usePaperActions'
import { WorkingPaper } from '../paper/WorkingPaper'
import { navigate, useAddress, usePage } from '../router'
import { SAMPLE_ID, useWorkspace } from '../workspace'
import { NeedsDataset } from './NeedsDataset'

const MODES = [
  { id: 'question', words: 'Ask', title: 'What do you want to know?' },
  { id: 'menus', words: 'Choose from menus', title: 'Build your question' },
  { id: 'sql', words: 'Check my SQL', title: 'Check a query' },
] as const

export function Ask() {
  const address = useAddress()
  const asked = address.searchParams.get('mode')
  const mode = MODES.find((m) => m.id === asked) ?? MODES[0]
  usePage(mode.id === 'question' ? 'Ask' : mode.title)
  const { dataset, main } = useWorkspace()
  const { run } = main
  const actions = usePaperActions(run?.request ?? null)

  // On a phone the paper is below the question, so bring it into view when a new answer starts.
  const paper = useRef<HTMLDivElement>(null)
  const seen = useRef(run?.request)
  const request = run?.request
  useEffect(() => {
    if (request === seen.current) return
    seen.current = request
    if (request && matchMedia('(max-width: 980px)').matches) {
      paper.current?.scrollIntoView({ block: 'start' })
    }
  }, [request])

  return (
    <div className={mode.id === 'sql' ? 'ask wide' : 'ask'}>
      <div className="side">
        <h1 tabIndex={-1}>{mode.title}</h1>
        <div className="modes" role="group" aria-label="How to ask">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              aria-pressed={m === mode}
              onClick={() => {
                navigate(m.id === 'question' ? '/ask' : `/ask?mode=${m.id}`, { replace: true })
              }}
            >
              {m.words}
            </button>
          ))}
        </div>
        <NeedsDataset>
          {mode.id === 'question' && <QuestionForm key={dataset?.id} />}
          {mode.id === 'menus' && <MenuForm key={dataset?.id} />}
          {mode.id === 'sql' && <SqlForm />}
        </NeedsDataset>
      </div>
      <div className="paper-place" ref={paper}>
        <WorkingPaper
          run={run}
          empty={
            dataset && dataset.id !== SAMPLE_ID
              ? 'Your files are ready. Pick a question, or write a query.'
              : 'Pick a question, or check a query you already have.'
          }
          onRetry={() => {
            if (run) main.start(run.request, run.title)
          }}
          actions={actions}
        />
      </div>
    </div>
  )
}
