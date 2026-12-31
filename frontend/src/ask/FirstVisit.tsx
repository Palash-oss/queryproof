import { useState } from 'react'

const GUIDE_KEY = 'queryproof.guide'

/** A short guide for a first visit. Once closed, it stays closed in this browser. */
export function FirstVisit() {
  const [isClosed, setIsClosed] = useState(() => localStorage.getItem(GUIDE_KEY) === 'closed')
  if (isClosed) return null
  return (
    <aside className="guide" aria-labelledby="guide">
      <h2 id="guide">First time here?</h2>
      <ol>
        <li>Pick “What are our total sales?” from the list.</li>
        <li>Look at the stamp. It says whether to use the number.</li>
        <li>Choose “Show these rows” to see the proof.</li>
      </ol>
      <button
        type="button"
        className="link"
        onClick={() => {
          localStorage.setItem(GUIDE_KEY, 'closed')
          setIsClosed(true)
        }}
      >
        Got it<span className="hidden">, close this guide</span>
      </button>
    </aside>
  )
}
