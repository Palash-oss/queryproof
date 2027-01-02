import type { SearchableItem } from '@astryxdesign/core/Typeahead'

export type Found = SearchableItem<{ group: string; act: () => void }>

const MOST_IN_A_GROUP = 6

/** Everything whose name holds each typed word, in any order. A few from each group, so that a
    long history never pushes the pages out of sight. */
export function search(all: Found[], query: string): Found[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  const inGroup = new Map<string, number>()
  return all.filter((found) => {
    const name = found.label.toLowerCase()
    if (!words.every((word) => name.includes(word))) return false
    const group = found.auxiliaryData?.group ?? ''
    const shown = inGroup.get(group) ?? 0
    inGroup.set(group, shown + 1)
    return shown < MOST_IN_A_GROUP + (group === 'Go to' ? 1 : 0)
  })
}
