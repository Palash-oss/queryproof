import { useState } from 'react'
import { Link } from '../router'
import { useData } from '../workspace'
import { PAGES } from './pages'

const isHere = (to: string, pathname: string) =>
  pathname === to || (to === '/history' && pathname.startsWith('/answers/'))

export function Header({ pathname, onFind }: { pathname: string; onFind: () => void }) {
  // Remembers the page it was opened on, so that following a link closes it.
  const [openOn, setOpenOn] = useState<string | null>(null)
  const isOpen = openOn === pathname
  return (
    <header
      className="top"
      onKeyDown={(event) => {
        if (event.key === 'Escape') setOpenOn(null)
      }}
    >
      <div className="top-row">
        <Link to="/" className="brand" current={pathname === '/'}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M3.5 13.5C6 15.5 7.8 17.6 9.3 20 12 13 15.5 8 21 3.5" />
          </svg>
          QueryProof
        </Link>
        <button
          type="button"
          className="menu-button"
          aria-expanded={isOpen}
          aria-controls="main-menu"
          onClick={() => {
            setOpenOn(isOpen ? null : pathname)
          }}
        >
          {isOpen ? 'Close' : 'Menu'}
        </button>
        <nav id="main-menu" aria-label="Main" className={isOpen ? 'open' : undefined}>
          {PAGES.map(([to, words]) => (
            <Link key={to} to={to} current={isHere(to, pathname)}>
              {words}
            </Link>
          ))}
        </nav>
        <button type="button" className="find" aria-keyshortcuts="Control+K Meta+K" onClick={onFind}>
          Find
          <kbd aria-hidden="true">Ctrl K</kbd>
        </button>
        <DatasetSwitcher />
      </div>
    </header>
  )
}

/** Which data is being asked about, and a way to change it when there is more than one. */
function DatasetSwitcher() {
  const { datasets, dataset, select, busy } = useData()
  if (!dataset) return null
  const all = datasets.state === 'ready' ? datasets.value : []
  if (all.length < 2) {
    return (
      <span className="dataset" title={dataset.name}>
        <span className="hidden">Using</span> {dataset.name}
      </span>
    )
  }
  return (
    <select
      className="dataset"
      aria-label="Data to ask about"
      value={dataset.id}
      disabled={busy !== null}
      onChange={(event) => {
        select(event.target.value)
      }}
    >
      {all.map((d) => (
        <option key={d.id} value={d.id}>
          {d.name}
        </option>
      ))}
    </select>
  )
}
