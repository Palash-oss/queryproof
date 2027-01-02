import {
  createContext,
  use,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Context,
  type ReactNode,
} from 'react'
import {
  asProblem,
  deleteDataset,
  getDatasets,
  getStatus,
  openPracticeFiles,
  saveDefinitions,
  uploadFiles,
  type Dataset,
  type Definition,
  type FileFinding,
  type Problem,
  repairFinding,
} from './api'
import { count } from './format'
import { navigate } from './router'
import { useLoad, type Loaded } from './useLoad'
import { pack, whyNotCsv } from './upload'
import { useRun, type Runner } from './useRun'

export const SAMPLE_ID = 'sample'
export const HOME_QUESTION = 'What are our total sales?'

// Only the id is kept. The data itself never goes into browser storage.
const STORAGE_KEY = 'queryproof.dataset'
const FILES_GONE = { text: 'Your files were deleted. This is the sample shop.' }

export interface Notice {
  text: string
  /** What to do about it, for a problem. */
  fix?: string
  isError?: boolean
  /** The page it belongs to. Without one it shows on every page. */
  path?: string
}

/** The datasets, and everything that changes them. */
interface Data {
  datasets: Loaded<Dataset[]> & { retry: () => void }
  /** The dataset being asked about. Null until the list has loaded. */
  dataset: Dataset | null
  select: (id: string) => void
  addFiles: (files: File[]) => void
  openPractice: () => void
  /** Repairs every row behind one finding of the file check. */
  repair: (finding: FileFinding) => void
  deleteCurrent: () => void
  setDefinitions: (definitions: Definition[]) => Promise<void>
  /** Call this when the server can't find something that belongs to the dataset. */
  noteProblem: (problem: Problem) => void
  busy: string | null
  aiAvailable: boolean | null
  buildCommit: string | null
}

interface Notices {
  notice: Notice | null
  dismissNotice: () => void
}

/** What is being asked on the Ask page, and its answer. */
interface Asking {
  main: Runner
  sql: string
  setSql: (sql: string) => void
  question: string
  setQuestion: (question: string) => void
}

/** The live answer on the home page. */
interface HomeAnswer {
  home: Runner
  startHome: () => void
}

// One context each, so that typing a question or a step of an answer arriving draws only the
// parts of the page that show it.
const DataContext = createContext<Data | null>(null)
const NoticeContext = createContext<Notices | null>(null)
const AskingContext = createContext<Asking | null>(null)
const HomeContext = createContext<HomeAnswer | null>(null)

function useNeeded<T>(context: Context<T | null>): T {
  const value = use(context)
  if (value === null) throw new Error('This needs a WorkspaceProvider around it')
  return value
}

export const useData = () => useNeeded(DataContext)
export const useNotices = () => useNeeded(NoticeContext)
export const useAsking = () => useNeeded(AskingContext)

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const loaded = useLoad('datasets', getDatasets)
  const status = useLoad('status', getStatus)
  // Changes made here since the list loaded.
  const [changed, setChanged] = useState<Dataset[] | null>(null)
  const [chosenId, setChosenId] = useState(() => sessionStorage.getItem(STORAGE_KEY) ?? SAMPLE_ID)
  const [busy, setBusy] = useState<string | null>(null)
  const [given, setGiven] = useState<Notice | null>(null)
  const [sql, setSql] = useState('')
  const [question, setQuestion] = useState('')

  const setNotice = useCallback((notice: Notice | null) => {
    setGiven(notice && { ...notice, path: location.pathname })
  }, [])

  const list = changed ?? (loaded.state === 'ready' ? loaded.value : null)
  const chosen = list?.find((d) => d.id === chosenId)
  const dataset = chosen ?? list?.find((d) => d.id === SAMPLE_ID) ?? null
  const isGone = list !== null && chosen === undefined
  const notice = given ?? (isGone ? FILES_GONE : null)

  const datasets = useMemo<Data['datasets']>(
    () => (changed ? { state: 'ready', value: changed, retry: loaded.retry } : loaded),
    [changed, loaded],
  )

  const noteProblem = useCallback((problem: Problem) => {
    if (!problem.code.includes('not_found')) return
    getDatasets().then(setChanged, () => undefined)
  }, [])
  const main = useRun(noteProblem)
  const home = useRun()

  const { clear: clearMain } = main
  const { clear: clearHome, start: startHomeRun } = home

  const select = useCallback(
    (id: string) => {
      sessionStorage.setItem(STORAGE_KEY, id)
      setChosenId(id)
      setNotice(null)
      setSql('')
      setQuestion('')
      clearMain()
    },
    [clearMain, setNotice],
  )

  const dismissNotice = useCallback(() => {
    if (isGone) select(SAMPLE_ID)
    setNotice(null)
  }, [isGone, select, setNotice])

  const startHome = useCallback(() => {
    startHomeRun({ dataset_id: SAMPLE_ID, question: HOME_QUESTION }, HOME_QUESTION)
  }, [startHomeRun])

  /** Runs a change to the datasets, one at a time, and shows whatever goes wrong. */
  const working = useRef(false)
  const change = useCallback((step: string, work: () => Promise<void>) => {
    if (working.current) return
    working.current = true
    setBusy(step)
    setNotice(null)
    work()
      .catch((error: unknown) => {
        const { message, fix } = asProblem(error)
        setNotice({ text: message, fix, isError: true })
      })
      .finally(() => {
        working.current = false
        setBusy(null)
      })
  }, [setNotice])

  const show = useCallback(
    (added: Dataset, text: string) => {
      setChanged([...(list ?? []).filter((d) => d.id !== added.id), added])
      select(added.id)
      setNotice({ text: [text, ...added.notes].join(' ') })
    },
    [list, select, setNotice],
  )

  const currentId = dataset?.id ?? SAMPLE_ID
  const maxUpload = status.state === 'ready' ? status.value.max_upload_bytes : null
  const addFiles = useCallback(
    (files: File[]) => {
      if (files.length === 0) return
      navigate('/data')
      const problem = files.map(whyNotCsv).find((p) => p !== null)
      if (problem) {
        setNotice({ ...problem, isError: true })
        return
      }
      change(`Reading ${files.length === 1 ? (files[0]?.name ?? '') : count(files.length, 'file')}`, async () => {
        const packed = await pack(files, maxUpload)
        const added = await uploadFiles(packed, currentId === SAMPLE_ID ? null : currentId)
        const names = added.tables.map((t) => t.name)
        const beside =
          currentId === SAMPLE_ID
            ? ''
            : ` You now have ${String(names.length)} separate tables: ${names.join(', ')}. To use only the new one, choose Delete now, then add it again.`
        show(added, `Added ${count(files.length, 'file')}.${beside}`)
      })
    },
    [change, currentId, maxUpload, setNotice, show],
  )

  const openPractice = useCallback(() => {
    navigate('/data')
    change('Opening the practice files', async () => {
      show(await openPracticeFiles(), 'These are the practice files.')
    })
  }, [change, show])

  const repair = useCallback(
    (finding: FileFinding) => {
      change('Fixing your data', async () => {
        const repaired = await repairFinding(currentId, finding)
        setChanged((now) => (now ?? list ?? []).map((d) => (d.id === currentId ? repaired : d)))
        // The answer on the paper was about the rows as they were.
        clearMain()
        setNotice({ text: repaired.notes.at(-1) ?? 'Fixed.' })
      })
    },
    [change, clearMain, currentId, list, setNotice],
  )

  const deleteCurrent = useCallback(() => {
    if (currentId === SAMPLE_ID) return
    change('Deleting your files', async () => {
      await deleteDataset(currentId)
      setChanged((list ?? []).filter((d) => d.id !== currentId))
      select(SAMPLE_ID)
      setNotice({ text: 'Your files are deleted. This is the sample shop.' })
    })
  }, [change, currentId, list, select, setNotice])

  const setDefinitions = useCallback(
    async (definitions: Definition[]) => {
      const saved = await saveDefinitions(currentId, definitions)
      setChanged((now) =>
        (now ?? list ?? []).map((d) => (d.id === currentId ? { ...d, definitions: saved } : d)),
      )
      // The home page's answer was checked against the old definitions.
      if (currentId === SAMPLE_ID) clearHome()
    },
    [clearHome, currentId, list],
  )

  // Files on a page that was left open are deleted on time. Say so when it happens.
  const deleteAt = dataset?.delete_at ?? null
  useEffect(() => {
    if (deleteAt === null) return
    const wait = new Date(deleteAt).getTime() - Date.now() + 2000
    if (!(wait > 0 && wait < 2 ** 31)) return
    const timer = setTimeout(() => {
      getDatasets().then(setChanged, () => undefined)
    }, wait)
    return () => {
      clearTimeout(timer)
    }
  }, [deleteAt])

  const aiAvailable = status.state === 'ready' ? status.value.ai_available : null
  const buildCommit = status.state === 'ready' ? status.value.build_commit : null
  const data = useMemo<Data>(
    () => ({
      datasets,
      dataset,
      select,
      addFiles,
      openPractice,
      repair,
      deleteCurrent,
      setDefinitions,
      noteProblem,
      busy,
      aiAvailable,
      buildCommit,
    }),
    [
      datasets,
      dataset,
      select,
      addFiles,
      openPractice,
      repair,
      deleteCurrent,
      setDefinitions,
      noteProblem,
      busy,
      aiAvailable,
      buildCommit,
    ],
  )
  const notices = useMemo<Notices>(() => ({ notice, dismissNotice }), [notice, dismissNotice])
  const asking = useMemo<Asking>(
    () => ({ main, sql, setSql, question, setQuestion }),
    [main, sql, question],
  )
  const homeAnswer = useMemo<HomeAnswer>(() => ({ home, startHome }), [home, startHome])
  return (
    <DataContext value={data}>
      <NoticeContext value={notices}>
        <AskingContext value={asking}>
          <HomeContext value={homeAnswer}>{children}</HomeContext>
        </AskingContext>
      </NoticeContext>
    </DataContext>
  )
}

/** Loads something about the current dataset, and notices if the dataset has been deleted. */
export function useDatasetLoad<T>(
  key: string,
  load: (id: string, signal: AbortSignal) => Promise<T>,
) {
  const { dataset, noteProblem } = useData()
  // The definitions and tables are in the key because the menus and file check depend on them.
  const version = dataset && JSON.stringify([dataset.id, dataset.tables, dataset.definitions, dataset.notes])
  const id = dataset?.id ?? ''
  const loaded = useLoad(version && `${key} ${version}`, (signal) => load(id, signal))
  const problem = loaded.state === 'failed' ? loaded.problem : null
  useEffect(() => {
    if (problem) noteProblem(problem)
  }, [problem, noteProblem])
  return loaded
}

/** The live answer about total sales. Asked once per visit, and kept while moving between pages. */
export function useHomeAnswer() {
  const { home, startHome } = useNeeded(HomeContext)
  const isEmpty = home.run === null
  useEffect(() => {
    if (!isEmpty) return
    // Development mounts twice, and the wait keeps that from asking twice.
    const timer = setTimeout(startHome)
    return () => {
      clearTimeout(timer)
    }
  }, [isEmpty, startHome])
  return { home, startHome }
}
