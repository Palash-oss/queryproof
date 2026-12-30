import { useEffect, useState } from 'react'
import { Ask } from './pages/Ask'
import { Data } from './pages/Data'
import { Definitions } from './pages/Definitions'
import { History } from './pages/History'
import { Home } from './pages/Home'
import { Privacy } from './pages/Privacy'
import { SavedAnswer } from './pages/SavedAnswer'
import { TestIt } from './pages/TestIt'
import { Link, useAddress, usePage } from './router'
import { useWorkspace, WorkspaceProvider } from './workspace'

const NAV = [
  ['/ask', 'Ask'],
  ['/data', 'Data'],
  ['/definitions', 'Definitions'],
  ['/test', 'Test it'],
  ['/history', 'History'],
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
  const { dataset } = useWorkspace()
  return (
    <>
      <a className="skip" href="#main">
        Skip to the page
      </a>
      <header className="top">
        <Link to="/" className="brand" current={pathname === '/'}>
          QueryProof
        </Link>
        <nav aria-label="Main">
          {NAV.map(([to, words]) => (
            <Link
              key={to}
              to={to}
              current={pathname === to || (to === '/history' && pathname.startsWith('/answers/'))}
            >
              {words}
            </Link>
          ))}
        </nav>
        {dataset && (
          <span className="dataset" title={dataset.name}>
            <span className="hidden">Using</span> {dataset.name}
          </span>
        )}
      </header>
      <main id="main" tabIndex={-1}>
        <NoticeStrip />
        <Page pathname={pathname} />
      </main>
      <footer>
        <Link to="/privacy" className="link">
          Privacy
        </Link>
      </footer>
      <DropZone />
    </>
  )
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
  usePage('Page not found')
  return (
    <div className="page">
      <h1 tabIndex={-1}>There&apos;s nothing here</h1>
      <p className="sub">
        Check the address, or{' '}
        <Link to="/ask" className="link">
          ask a question
        </Link>
        .
      </p>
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
          <div className="note">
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
      <p>Drop your CSV files to add them</p>
    </div>
  )
}
