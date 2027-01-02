import { lazy, Suspense, useCallback, useState } from 'react'
import { Ask } from './pages/Ask'
import { Home } from './pages/Home'
import { decode, NotFound } from './pages/NotFound'
import { useAddress } from './router'
import { DropZone } from './shell/DropZone'
import { Footer } from './shell/Footer'
import { Header } from './shell/Header'
import { NoticeStrip } from './shell/Notices'
import { useShortcuts } from './shell/useShortcuts'
import { WorkspaceProvider } from './workspace'

// The two pages people arrive on come with the app. The others load when they are opened.
const Data = lazy(async () => ({ default: (await import('./pages/Data')).Data }))
const Definitions = lazy(async () => ({
  default: (await import('./pages/Definitions')).Definitions,
}))
const TestIt = lazy(async () => ({ default: (await import('./pages/TestIt')).TestIt }))
const History = lazy(async () => ({ default: (await import('./pages/History')).History }))
const SavedAnswer = lazy(async () => ({
  default: (await import('./pages/SavedAnswer')).SavedAnswer,
}))
const Privacy = lazy(async () => ({ default: (await import('./pages/Privacy')).Privacy }))
// Brings a component library with it, so it waits until somebody asks for it.
const Find = lazy(() => import('./find/Find'))

export function App() {
  return (
    <WorkspaceProvider>
      <Shell />
    </WorkspaceProvider>
  )
}

function Shell() {
  const { pathname } = useAddress()
  const [finding, setFinding] = useState(false)
  const openFind = useCallback(() => {
    setFinding(true)
  }, [])
  useShortcuts(openFind)
  return (
    <>
      <a className="skip" href="#main">
        Skip to the page
      </a>
      <Header pathname={pathname} onFind={openFind} />
      <main id="main" tabIndex={-1}>
        <NoticeStrip />
        <Suspense fallback={<div className="page" aria-busy="true" />}>
          <Page pathname={pathname} />
        </Suspense>
      </main>
      <Footer />
      <DropZone />
      {finding && (
        <Suspense fallback={null}>
          <Find
            onClose={() => {
              setFinding(false)
            }}
          />
        </Suspense>
      )}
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
