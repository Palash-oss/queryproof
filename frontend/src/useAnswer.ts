import { useCallback, useEffect, useState } from 'react'
import { askQuestion, type Outcome } from './api'

interface Request {
  datasetId: string
  question: string
}

/**
 * Asks the first question straight away, and another each time `ask` is called.
 * `outcome` is null while the current question is being answered.
 */
export function useAnswer(datasetId: string, firstQuestion: string) {
  // Every ask makes a new object, so asking the same question twice still runs it twice.
  const [request, setRequest] = useState<Request>({ datasetId, question: firstQuestion })
  const [finished, setFinished] = useState<{ request: Request; outcome: Outcome } | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    void askQuestion(request.datasetId, request.question, controller.signal).then((outcome) => {
      if (!controller.signal.aborted) setFinished({ request, outcome })
    })
    return () => {
      controller.abort()
    }
  }, [request])

  const ask = useCallback(
    (question: string) => {
      setRequest({ datasetId, question })
    },
    [datasetId],
  )

  return {
    question: request.question,
    outcome: finished?.request === request ? finished.outcome : null,
    ask,
  }
}
