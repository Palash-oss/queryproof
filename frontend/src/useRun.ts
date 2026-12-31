import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  asProblem,
  isAbort,
  streamAnswer,
  type Answer,
  type AnswerEvent,
  type AnswerRequest,
  type Check,
  type Problem,
} from './api'

/** One answer being made: what was asked, what has arrived so far, and how it ended. */
export interface Run {
  request: AnswerRequest
  title: string
  /** The steps announced so far. The last one is happening now. */
  steps: string[]
  /** The first query, once it's written. */
  sql?: string
  checks: Check[]
  answer: Answer | null
  problem: Problem | null
}

const FIRST_STEP = 'Getting started'

function withEvent(run: Run, event: AnswerEvent): Run {
  switch (event.name) {
    case 'reading':
      return { ...run, steps: [...run.steps.filter((s) => s !== FIRST_STEP), event.data.step] }
    case 'query':
      return { ...run, sql: event.data.sql }
    case 'checks':
      return { ...run, checks: event.data.checks }
    case 'done':
      return { ...run, answer: event.data }
    default:
      return run
  }
}

export interface Runner {
  run: Run | null
  start: (request: AnswerRequest, title: string) => void
  /** Stops whatever is running and empties the paper. */
  clear: () => void
}

/** Runs one question at a time. Starting another cancels the one before. */
export function useRun(onProblem?: (problem: Problem, request: AnswerRequest) => void): Runner {
  const [run, setRun] = useState<Run | null>(null)
  const controller = useRef<AbortController | null>(null)
  const report = useRef(onProblem)
  useEffect(() => {
    report.current = onProblem
  })

  const clear = useCallback(() => {
    controller.current?.abort()
    setRun(null)
  }, [])

  const start = useCallback((request: AnswerRequest, title: string) => {
    controller.current?.abort()
    const mine = new AbortController()
    controller.current = mine
    setRun({ request, title, steps: [FIRST_STEP], checks: [], answer: null, problem: null })
    const update = (change: (run: Run) => Run) => {
      if (!mine.signal.aborted) setRun((now) => (now ? change(now) : now))
    }
    streamAnswer(
      request,
      (event) => {
        update((now) => withEvent(now, event))
      },
      mine.signal,
    ).catch((error: unknown) => {
      if (mine.signal.aborted || isAbort(error)) return
      const problem = asProblem(error)
      update((now) => ({ ...now, problem }))
      report.current?.(problem, request)
    })
  }, [])

  useEffect(
    () => () => {
      controller.current?.abort()
    },
    [],
  )

  return useMemo(() => ({ run, start, clear }), [run, start, clear])
}
