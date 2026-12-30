import { useEffect, useSyncExternalStore, type MouseEvent, type ReactNode } from 'react'

/** A tiny router on the History API. Every address is real, so Back and reload work. */

const listeners = new Set<() => void>()
const notify = () => {
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void) {
  if (listeners.size === 0) addEventListener('popstate', notify)
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
    if (listeners.size === 0) removeEventListener('popstate', notify)
  }
}

export function navigate(to: string, { replace = false } = {}) {
  if (to === location.pathname + location.search) return
  const isNewPage = to.split('?')[0] !== location.pathname
  if (replace) history.replaceState(null, '', to)
  else history.pushState(null, '', to)
  if (isNewPage) scrollTo(0, 0)
  notify()
}

/** The path and search, such as "/ask?mode=sql". */
export function useAddress(): URL {
  const address = useSyncExternalStore(subscribe, () => location.pathname + location.search)
  return new URL(address, location.origin)
}

interface LinkProps {
  to: string
  className?: string
  current?: boolean
  children: ReactNode
}

export function Link({ to, className, current = false, children }: LinkProps) {
  function follow(event: MouseEvent) {
    // Leave "open in a new tab" and the like to the browser.
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    navigate(to)
  }
  return (
    <a href={to} className={className} aria-current={current ? 'page' : undefined} onClick={follow}>
      {children}
    </a>
  )
}

let firstPage = true

/** Sets the title, and after the first page moves focus to the heading so the change is announced. */
export function usePage(title: string) {
  useEffect(() => {
    document.title = title === '' ? 'QueryProof' : `${title} · QueryProof`
  }, [title])
  useEffect(() => {
    if (!firstPage) document.querySelector<HTMLElement>('main h1')?.focus({ preventScroll: true })
    // Wait, so that development's double mount still counts as one first page.
    const timer = setTimeout(() => {
      firstPage = false
    })
    return () => {
      clearTimeout(timer)
    }
  }, [])
}
