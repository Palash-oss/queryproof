import { useCallback, useEffect, useMemo, useState } from 'react'
import { asProblem, isAbort, type Problem } from './api'

export type Loaded<T> =
  | { state: 'loading' }
  | { state: 'ready'; value: T }
  | { state: 'failed'; problem: Problem }

/**
 * Loads something for as long as `key` stays the same. A null key loads nothing.
 * Give everything that `load` depends on in the key.
 */
export function useLoad<T>(
  key: string | null,
  load: (signal: AbortSignal) => Promise<T>,
): Loaded<T> & { retry: () => void } {
  const [attempt, setAttempt] = useState(0)
  const [found, setFound] = useState<{ key: string; loaded: Loaded<T> } | null>(null)
  const current = key === null ? null : `${String(attempt)} ${key}`

  useEffect(() => {
    if (current === null) return
    const controller = new AbortController()
    load(controller.signal).then(
      (value) => {
        if (!controller.signal.aborted) setFound({ key: current, loaded: { state: 'ready', value } })
      },
      (error: unknown) => {
        if (controller.signal.aborted || isAbort(error)) return
        setFound({ key: current, loaded: { state: 'failed', problem: asProblem(error) } })
      },
    )
    return () => {
      controller.abort()
    }
    // `load` is a new function on every render. The key stands for it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current])

  const retry = useCallback(() => {
    setAttempt((n) => n + 1)
  }, [])
  // The same object until something changes, so that it can be passed on without redrawing.
  return useMemo(() => {
    const loaded: Loaded<T> = found && found.key === current ? found.loaded : { state: 'loading' }
    return { ...loaded, retry }
  }, [found, current, retry])
}
