import '@astryxdesign/core/astryx.css'
import { CommandPalette } from '@astryxdesign/core/CommandPalette'
import { useMemo, type KeyboardEvent } from 'react'
import { getHistory, getQuestions } from '../api'
import { useAsk } from '../ask/useAsk'
import { LABEL_WORDS } from '../format'
import { navigate } from '../router'
import { PAGES } from '../shell/pages'
import { useLoad } from '../useLoad'
import { useData, useDatasetLoad } from '../workspace'
import { search, type Found } from './search'

/** Ctrl K: every page, question, dataset and earlier answer, by typing part of its name. */
export default function Find({ onClose }: { onClose: () => void }) {
  const { datasets, dataset, select } = useData()
  const ask = useAsk()
  const questions = useDatasetLoad('questions', getQuestions)
  const history = useLoad('history', getHistory)

  const all = useMemo<Found[]>(() => {
    const item = (group: string, id: string, label: string, act: () => void): Found => ({
      id: `${group} ${id}`,
      label,
      auxiliaryData: { group, act },
    })
    const others =
      datasets.state === 'ready' ? datasets.value.filter((d) => d.id !== dataset?.id) : []
    return [
      ...PAGES.map(([to, words]) =>
        item('Go to', to, words, () => {
          navigate(to)
        }),
      ),
      ...(
        [
          ['/ask?mode=menus', 'Choose from menus'],
          ['/ask?mode=sql', 'Check my SQL'],
        ] as const
      ).map(([to, words]) =>
        item('Go to', to, words, () => {
          navigate(to)
        }),
      ),
      ...(questions.state === 'ready' ? questions.value : []).map(({ question }) =>
        item('Ask', question, question, () => {
          ask(question)
        }),
      ),
      ...others.map((d) =>
        item('Change data', d.id, `Use ${d.name}`, () => {
          select(d.id)
        }),
      ),
      ...(history.state === 'ready' ? history.value : []).slice(0, 50).map((past) => {
        const asked = past.question ?? past.sql?.replace(/\s+/g, ' ') ?? 'Your query'
        const label = past.label === null ? 'Asked back' : LABEL_WORDS[past.label]
        return item('Earlier answers', past.id, `${asked} (${label})`, () => {
          navigate(`/answers/${encodeURIComponent(past.id)}`)
        })
      }),
    ]
  }, [ask, dataset, datasets, history, questions, select])

  // A new source makes an open palette show what has just loaded.
  const source = useMemo(
    () => ({ search: (query: string) => search(all, query), bootstrap: () => search(all, '') }),
    [all],
  )

  function choose(found: Found | undefined) {
    if (!found) return
    onClose()
    found.auxiliaryData?.act()
  }

  /** Enter takes the first match. The palette itself waits for an arrow key first. */
  function onEnter(event: KeyboardEvent) {
    const box = event.target
    if (event.key !== 'Enter' || event.nativeEvent.isComposing) return
    if (!(box instanceof HTMLInputElement) || box.value.trim() === '') return
    if (box.getAttribute('aria-activedescendant')) return
    event.preventDefault()
    event.stopPropagation()
    choose(search(all, box.value)[0])
  }

  return (
    <div className="find-box" onKeyDownCapture={onEnter}>
      <CommandPalette
        isOpen
        onOpenChange={(isOpen) => {
          if (!isOpen) onClose()
        }}
        searchSource={source}
        label="Find"
        value=""
        emptySearchText="Nothing matches. Press Escape to close."
        onValueChange={(id) => {
          choose(all.find((found) => found.id === id))
        }}
      />
    </div>
  )
}
