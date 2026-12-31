import { useEffect, useState } from 'react'
import { QUESTION_BOX_ID } from './ask/QuestionForm'
import { Ask } from './pages/Ask'
import { Data } from './pages/Data'
import { Definitions } from './pages/Definitions'
import { History } from './pages/History'
import { Home } from './pages/Home'
import { Privacy } from './pages/Privacy'
import { SavedAnswer } from './pages/SavedAnswer'
import { TestIt } from './pages/TestIt'
import { Link, navigate, useAddress, usePage } from './router'
import { useWorkspace, WorkspaceProvider } from './workspace'

const NAV = [
  ['/ask', 'Ask'],
  ['/data', 'Data'],
  ['/definitions', 'Definitions'],
  ['/test', 'Test it'],
  ['/history', 'History'],
] as const

const FOOT = [
  ['/ask', 'Ask a question'],
  ['/data', 'Add your files'],
  ['/definitions', 'Say what words mean'],
  ['/test', 'Try to trick it'],
  ['/history', 'Earlier answers'],
  ['/privacy', 'Privacy'],
] as const

export function App() {
  return (
    <WorkspaceProvider>
      <Shell />
    </WorkspaceProvider>
  )
}

function Shell() {
  const { pathname } = useAddress()
  useSlashToAsk()
  return (
    <>
      <a className="skip" href="#main">
        Skip to the page
      </a>
      <Header pathname={pathname} />
      <main id="main" tabIndex={-1}>
        <NoticeStrip />
        <Page pathname={pathname} />
      </main>
      <Footer />
      <DropZone />
    </>
  )
}

const isHere = (to: string, pathname: string) =>
  pathname === to || (to === '/history' && pathname.startsWith('/answers/'))

function Header({ pathname }: { pathname: string }) {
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
          {NAV.map(([to, words]) => (
            <Link key={to} to={to} current={isHere(to, pathname)}>
              {words}
            </Link>
          ))}
        </nav>
        <DatasetSwitcher />
      </div>
    </header>
  )
}

/** Which data is being asked about, and a way to change it when there is more than one. */
function DatasetSwitcher() {
  const { datasets, dataset, select, busy } = useWorkspace()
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

function Footer() {
  const { buildCommit } = useWorkspace()
  return (
    <footer className="foot">
      <div className="foot-row">
        <p>
          <strong>QueryProof</strong> checks numbers before you use them.
        </p>
        <ul>
          {FOOT.map(([to, words]) => (
            <li key={to}>
              <Link to={to}>{words}</Link>
            </li>
          ))}
        </ul>
        <p className="foot-small">
          The AI never writes the number. The database works it out, and our checks decide how far to
          trust it. They can still miss things.
          {buildCommit !== null && ` Version ${buildCommit.slice(0, 7)}.`}
        </p>
      </div>
    </footer>
  )
}

/** Pressing "/" goes to the question box from any page, unless something is being typed. */
function useSlashToAsk() {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return
      const at = event.target instanceof Element ? event.target : null
      if (at?.closest('input, textarea, select, dialog, [contenteditable="true"]')) return
      event.preventDefault()
      navigate('/ask')
      // The page may have to be drawn first.
      setTimeout(() => document.getElementById(QUESTION_BOX_ID)?.focus())
    }
    addEventListener('keydown', onKey)
    return () => {
      removeEventListener('keydown', onKey)
    }
  }, [])
}

function Page({ pathname }: { pathname: string }) {
  switch (pathname) {
    case '/':
      return <Home />
    case '/ask':
      return <Ask />
    case '/data':
      return <Data />
    case '/definitions':
      return <Definitions />
    case '/test':
      return <TestIt />
    case '/history':
      return <History />
    case '/privacy':
      return <Privacy />
  }
  const id = /^\/answers\/([^/]+)$/.exec(pathname)?.[1]
  return id === undefined ? <NotFound /> : <SavedAnswer key={id} id={decode(id)} />
}

function decode(text: string): string {
  try {
    return decodeURIComponent(text)
  } catch {
    return text
  }
}

function NotFound() {
  const { pathname } = useAddress()
  usePage('Page not found')
  return (
    <div className="page lost">
      <section className="sheet">
        <div className="pad">
          <p className="lost-address">
            <s>{decode(pathname)}</s>
          </p>
          <h1 tabIndex={-1}>There&apos;s nothing here</h1>
          <p className="sub">
            This address doesn&apos;t match any page. It may have been typed wrongly, or an old link
            may have changed.
          </p>
          <div className="buttons">
            <Link to="/ask" className="button">
              Ask a question
            </Link>
            <Link to="/" className="button quiet">
              Go to the home page
            </Link>
          </div>
        </div>
      </section>
    </div>
  )
}

/** News about the data: being read, added, deleted, or what went wrong. */
function NoticeStrip() {
  const { busy, notice, dismissNotice } = useWorkspace()
  const { pathname } = useAddress()
  const shown = notice && (notice.path === undefined || notice.path === pathname) ? notice : null
  return (
    <>
      <div role="status">
        {busy !== null && (
          <div className="note busy">
            <p>{busy}…</p>
          </div>
        )}
        {shown && !shown.isError && (
          <div className="note">
            <p>{shown.text}</p>
            <button type="button" className="link" onClick={dismissNotice}>
              Dismiss
            </button>
          </div>
        )}
      </div>
      {shown?.isError && (
        <div className="note error" role="alert">
          <p>
            <strong>{shown.text}</strong> {shown.fix}
          </p>
          <button type="button" className="link" onClick={dismissNotice}>
            Dismiss
          </button>
        </div>
      )}
    </>
  )
}

/** CSV files can be dropped anywhere on any page. */
function DropZone() {
  const { addFiles, busy } = useWorkspace()
  const [isOver, setIsOver] = useState(false)

  useEffect(() => {
    const hasFiles = (event: DragEvent) => event.dataTransfer?.types.includes('Files') ?? false
    const over = (event: DragEvent) => {
      if (!hasFiles(event)) return
      event.preventDefault()
      setIsOver(true)
    }
    const leave = (event: DragEvent) => {
      // Moving between elements also fires this, but then there is a next element.
      if (event.relatedTarget === null) setIsOver(false)
    }
    const drop = (event: DragEvent) => {
      if (!hasFiles(event)) return
      event.preventDefault()
      setIsOver(false)
      if (busy === null) addFiles([...(event.dataTransfer?.files ?? [])])
    }
    addEventListener('dragover', over)
    addEventListener('dragleave', leave)
    addEventListener('drop', drop)
    return () => {
      removeEventListener('dragover', over)
      removeEventListener('dragleave', leave)
      removeEventListener('drop', drop)
    }
  }, [addFiles, busy])

  if (!isOver) return null
  return (
    <div className="drop-zone" aria-hidden="true">
      <p>
        Drop your CSV files
        <small>They&apos;ll be read and checked straight away</small>
      </p>
    </div>
  )
}
