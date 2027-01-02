import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'

// Parts of a browser that jsdom doesn't have.
class NoResizeObserver {
  observe() {
    // Nothing is laid out in jsdom, so nothing ever changes size.
  }
  unobserve() {
    // As above.
  }
  disconnect() {
    // As above.
  }
}

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', NoResizeObserver)
  const nothing = () => undefined
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    addListener: nothing,
    removeListener: nothing,
    addEventListener: nothing,
    removeEventListener: nothing,
  }))
  vi.stubGlobal('scrollTo', () => undefined)
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList
})

afterEach(() => {
  cleanup()
  // Astryx keeps its place for screen reader news on the page after Find closes.
  document.body.replaceChildren()
  vi.unstubAllGlobals()
  sessionStorage.clear()
  localStorage.clear()
  history.replaceState(null, '', '/')
})
