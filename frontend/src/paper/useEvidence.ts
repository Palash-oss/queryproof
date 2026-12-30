import { useCallback, useRef, useState } from 'react'
import { asProblem, type Problem, type Result } from '../api'

const PAGE = 100

export interface EvidencePages {
  result: Result | null
  loading: boolean
  problem: Problem | null
}

export type FetchEvidence = (id: string, offset: number, limit: number) => Promise<Result>

/** Loads the rows behind each problem in pages, and remembers which ones are open. */
export function useEvidence(fetchPage: FetchEvidence) {
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set())
  const [pages, setPages] = useState<Record<string, EvidencePages>>({})
  const latest = useRef<Record<string, EvidencePages>>({})

  const loadMore = useCallback(
    async (id: string) => {
      const before = latest.current[id]
      if (before?.loading) return
      const set = (now: EvidencePages) => {
        latest.current = { ...latest.current, [id]: now }
        setPages(latest.current)
      }
      const had = before?.result ?? null
      set({ result: had, loading: true, problem: null })
      try {
        const more = await fetchPage(id, had?.rows.length ?? 0, PAGE)
        set({
          result: { ...more, rows: [...(had?.rows ?? []), ...more.rows] },
          loading: false,
          problem: null,
        })
      } catch (error) {
        set({ result: had, loading: false, problem: asProblem(error) })
      }
    },
    [fetchPage],
  )

  const toggle = useCallback(
    (id: string) => {
      setOpen((now) => {
        const next = new Set(now)
        if (!next.delete(id)) next.add(id)
        return next
      })
      const known = latest.current[id]
      if (!known?.result) void loadMore(id)
    },
    [loadMore],
  )

  /** Opens several at once and waits for their rows, ready for printing. */
  const openAll = useCallback(
    async (ids: string[]) => {
      setOpen(new Set(ids))
      await Promise.all(ids.filter((id) => !latest.current[id]?.result).map(loadMore))
    },
    [loadMore],
  )

  return { open, pages, toggle, loadMore, openAll }
}

export type Evidence = ReturnType<typeof useEvidence>
