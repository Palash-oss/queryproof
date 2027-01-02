/** The HTTP API, in the shapes docs/CONTRACT.md gives. Nothing else in the app calls fetch. */
import { readEvents, StreamStalled } from './sse'

export type Cell = string | number | boolean | null
export type ColumnType = 'text' | 'number' | 'date' | 'yes_no'
export type CheckState = 'fine' | 'problem' | 'stopped' | 'not_checked'
export type TrustLabel = 'verified' | 'checks_passed' | 'check_this' | 'cant_answer'

export interface Column {
  name: string
  type: ColumnType
}

export interface Table {
  name: string
  columns: Column[]
  row_count: number
}

export interface Result {
  columns: Column[]
  rows: Cell[][]
  /** True when the row limit cut the result short. */
  truncated: boolean
}

export type Operator = '=' | '<>' | '<' | '<=' | '>' | '>='
/** `during` takes a year or a month, such as 2026 or 2026-02. */
export type MenuOperator = Operator | 'during'

export interface Definition {
  id: string
  on: boolean
  word: string
  table: string
  column: string
  rule: { column: string; op: Operator; value: string | number }
}

export interface Check {
  id: string
  name: string
  state: CheckState
  finding: string
  counts: Record<string, number>
  has_evidence: boolean
}

export interface DiffLine {
  kind: 'same' | 'removed' | 'added'
  text: string
}

export interface Inspection {
  sql: string
  checks: Check[]
  result: Result | null
  error: string | null
  correction: Correction | null
}

export interface Correction {
  explanation: string
  diff: DiffLine[]
  inspection: Inspection
}

export interface SecondQuery {
  sql: string
  result: Result | null
  agrees: boolean
}

export interface Answer {
  id: string
  dataset_id: string
  dataset_name: string
  /** An ISO 4217 code such as INR, or null when the currency isn't known. */
  currency: string | null
  kind: 'question' | 'sql' | 'menu'
  question: string | null
  written_by: 'ai' | 'prewritten' | 'person' | 'menu' | 'rules'
  /** How the question was read, when rules and not an AI wrote the query. */
  understood: string | null
  outcome: 'answered' | 'unclear' | 'refused'
  first: Inspection | null
  second: SecondQuery | null
  label: TrustLabel | null
  reason: string
  ask: string | null
  choices: string[]
  add: string | null
  model: string | null
  ms: number
  created_at: string
}

export interface Dataset {
  id: string
  name: string
  currency: string | null
  tables: Table[]
  links: { table: string; column: string; to_table: string; to_column: string }[]
  definitions: Definition[]
  delete_at: string | null
  notes: string[]
}

export interface FileFinding {
  kind:
    | 'repeated_rows'
    | 'repeated_id'
    | 'total_row'
    | 'blanks'
    | 'mixed_spelling'
    | 'misspelling'
    | 'mixed_dates'
    | 'text_among_numbers'
    | 'unusual_values'
    | 'future_dates'
    | 'no_match'
  table: string
  column: string | null
  finding: string
  counts: Record<string, number>
  /** What the button that repairs these rows says. Null when only a person can tell. */
  repair: string | null
}

export interface ColumnProfile {
  name: string
  type: ColumnType
  row_count: number
  blanks: number
  distinct: number
  lowest: Cell
  highest: Cell
  common: { value: Cell; count: number }[]
}

export interface MenuFilter {
  table: string
  column: string
  type: ColumnType
  words: string
  values: string[]
}

export interface Measure {
  how: 'total' | 'average' | 'count'
  table: string
  column: string | null
  words: string
  groups: { table: string; column: string; words: string }[]
  filters: MenuFilter[]
}

export interface MenuChoice {
  how: Measure['how']
  table: string
  column: string | null
  group: { table: string; column: string } | null
  filter: { table: string; column: string; op: MenuOperator; value: string | number } | null
  /** Keeps only this many groups: the highest, or the lowest when `highest` is false. */
  top?: number
  highest?: boolean
}

/** One way to split a number that has just been worked out. */
export interface Breakdown {
  /** The split alone, such as "by customer city". */
  words: string
  question: string
  choice: MenuChoice
}

export interface PastAnswer {
  id: string
  dataset_id: string
  dataset_name: string
  question: string | null
  sql: string | null
  label: TrustLabel | null
  created_at: string
}

export interface Status {
  ai_available: boolean
  /** The most that one upload may hold, after compression. */
  max_upload_bytes: number
  build_commit: string | null
}

export type AnswerRequest =
  | { dataset_id: string; question: string; choice?: string }
  | { dataset_id: string; sql: string }
  | { dataset_id: string; build: MenuChoice }

export type AnswerEvent =
  | { name: 'reading'; data: { step: string } }
  | { name: 'query'; data: { sql: string } }
  | { name: 'checks'; data: { checks: Check[]; result: Result | null } }
  | { name: 'correction'; data: Correction }
  | { name: 'second'; data: SecondQuery }
  | { name: 'done'; data: Answer }

/** What happened, and what to do about it. */
export class Problem extends Error {
  readonly code: string
  readonly fix: string

  constructor(code: string, message: string, fix: string) {
    super(message)
    this.name = 'Problem'
    this.code = code
    this.fix = fix
  }
}

const unreachable = () =>
  new Problem(
    'unreachable',
    "We can't reach the server.",
    'Check your internet connection, then try again.',
  )
const unreadable = () =>
  new Problem(
    'unreadable',
    "The server's reply couldn't be read.",
    'Wait a moment, then try again.',
  )
const connectionLost = () =>
  new Problem(
    'connection_lost',
    'The connection was lost before the answer was finished.',
    'Nothing was changed. You can ask again.',
  )

/** Turns anything thrown into something a person can read. */
export function asProblem(error: unknown): Problem {
  return error instanceof Problem ? error : unreachable()
}

export function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

function problemFrom(body: unknown): Problem {
  if (typeof body === 'object' && body !== null && 'message' in body) {
    const { code, message, fix } = body as Record<string, unknown>
    if (typeof message === 'string') {
      return new Problem(
        typeof code === 'string' ? code : 'unknown',
        message,
        typeof fix === 'string' ? fix : '',
      )
    }
  }
  return unreadable()
}

let hasSession = false
let firstRequest: Promise<void> | null = null

/**
 * The first reply sets the session cookie. Requests sent before it arrives would each get a session
 * of their own, and lose their answers. So the first one goes alone and the rest wait for it.
 */
async function fetchInSession(path: string, init: RequestInit): Promise<Response> {
  while (!hasSession && firstRequest) await firstRequest
  if (hasSession) return fetch(path, init)
  let release: () => void = () => undefined
  firstRequest = new Promise((resolve) => (release = resolve))
  try {
    const response = await fetch(path, init)
    hasSession = true
    return response
  } finally {
    firstRequest = null
    release()
  }
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  let response: Response
  try {
    response = await fetchInSession(path, init)
  } catch (error) {
    throw isAbort(error) ? error : unreachable()
  }
  if (response.ok) return response
  let body: unknown = null
  try {
    body = await response.json()
  } catch {
    // An error page that isn't ours. problemFrom explains it.
  }
  throw problemFrom(body)
}

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  return read<T>(await send(path, signal ? { signal } : {}))
}

async function read<T>(response: Response): Promise<T> {
  try {
    return (await response.json()) as T
  } catch (error) {
    throw isAbort(error) ? error : unreadable()
  }
}

function asJson(method: string, body: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

const part = encodeURIComponent
const page = (offset: number, limit: number) => `offset=${String(offset)}&limit=${String(limit)}`

export const getStatus = (signal?: AbortSignal) => get<Status>('/api/status', signal)
export const getDatasets = (signal?: AbortSignal) => get<Dataset[]>('/api/datasets', signal)

export async function uploadFiles(files: File[], addTo: string | null): Promise<Dataset> {
  const body = new FormData()
  for (const file of files) body.append('files', file, file.name)
  const path = addTo === null ? '/api/datasets' : `/api/datasets/${part(addTo)}/files`
  return read<Dataset>(await send(path, { method: 'POST', body }))
}

export const openPracticeFiles = async () =>
  read<Dataset>(await send('/api/datasets/practice', { method: 'POST' }))

export const practiceFileUrl = (name: string) => `/api/practice/${part(name)}`

export async function deleteDataset(id: string): Promise<void> {
  await send(`/api/datasets/${part(id)}`, { method: 'DELETE' })
}

export const getPreview = (id: string, table: string, signal?: AbortSignal) =>
  get<Result>(`/api/datasets/${part(id)}/preview/${part(table)}`, signal)

export const getColumn = (id: string, table: string, column: string, signal?: AbortSignal) =>
  get<ColumnProfile>(`/api/datasets/${part(id)}/columns/${part(table)}/${part(column)}`, signal)

export const getFileCheck = (id: string, signal?: AbortSignal) =>
  get<FileFinding[]>(`/api/datasets/${part(id)}/file-check`, signal)

/** Repairs every row behind one finding, in the copy kept on this site. */
export const repairFinding = async (id: string, { kind, table, column }: FileFinding) =>
  read<Dataset>(
    await send(`/api/datasets/${part(id)}/repairs`, asJson('POST', { kind, table, column })),
  )

export const getFileCheckEvidence = (id: string, index: number, offset: number, limit: number) =>
  get<Result>(
    `/api/datasets/${part(id)}/file-check/${String(index)}/evidence?${page(offset, limit)}`,
  )

export const getQuestions = (id: string, signal?: AbortSignal) =>
  get<{ question: string }[]>(`/api/datasets/${part(id)}/questions`, signal)

export const getMenus = (id: string, signal?: AbortSignal) =>
  get<{ measures: Measure[] }>(`/api/datasets/${part(id)}/menus`, signal)

export const saveDefinitions = async (id: string, definitions: Definition[]) =>
  read<Definition[]>(
    await send(`/api/datasets/${part(id)}/definitions`, asJson('PUT', definitions)),
  )

export const getAiMessage = (id: string, question: string, signal?: AbortSignal) =>
  get<{ message: string }>(
    `/api/datasets/${part(id)}/ai-message?question=${part(question)}`,
    signal,
  )

export const getHistory = (signal?: AbortSignal) => get<PastAnswer[]>('/api/answers', signal)
export const getAnswer = (id: string, signal?: AbortSignal) =>
  get<Answer>(`/api/answers/${part(id)}`, signal)

export const getBreakdowns = (answerId: string, signal?: AbortSignal) =>
  get<Breakdown[]>(`/api/answers/${part(answerId)}/breakdowns`, signal)

export const getEvidence = (answerId: string, check: string, offset: number, limit: number) =>
  get<Result>(`/api/answers/${part(answerId)}/evidence/${part(check)}?${page(offset, limit)}`)

export const getBenchmark = (signal?: AbortSignal) => get<unknown>('/api/benchmark', signal)

/** Resolves when `done` arrives. Throws a Problem on an error, or when the stream is cut off. */
export async function streamAnswer(
  request: AnswerRequest,
  onEvent: (event: AnswerEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await send('/api/answers', { ...asJson('POST', request), signal })
  if (!response.body) throw connectionLost()
  try {
    for await (const { name, data } of readEvents(response.body)) {
      let body: unknown
      try {
        body = JSON.parse(data)
      } catch {
        throw unreadable()
      }
      if (name === 'error') throw problemFrom(body)
      onEvent({ name, data: body } as AnswerEvent)
      if (name === 'done') return
    }
  } catch (error) {
    if (error instanceof Problem || isAbort(error)) throw error
    if (error instanceof StreamStalled || error instanceof TypeError) throw connectionLost()
    throw error
  }
  throw connectionLost()
}
