const LABELS = ['verified', 'checks_passed', 'check_this', 'cant_answer'] as const

export type TrustLabel = (typeof LABELS)[number]
export type Cell = string | number | boolean | null

export interface Answer {
  dataset_id: string
  dataset_name: string
  question: string
  first_sql: string
  columns: string[]
  rows: Cell[][]
  /** An ISO 4217 code such as INR, or null when the currency isn't known. */
  currency: string | null
  label: TrustLabel
  reason: string
}

/** What happened, and what to do about it. */
export interface Problem {
  message: string
  fix: string
}

export type Outcome = { ok: true; answer: Answer } | { ok: false; problem: Problem }

const TIMEOUT_MS = 30_000

const UNREACHABLE: Problem = {
  message: "We can't reach the server.",
  fix: 'Check your internet connection, then try again.',
}
const UNREADABLE: Problem = {
  message: "The server didn't send back an answer.",
  fix: 'Wait a moment, then try again.',
}

/** Asks a question about a dataset. Never rejects: a failure is an outcome with a message and a fix. */
export async function askQuestion(
  datasetId: string,
  question: string,
  signal: AbortSignal,
): Promise<Outcome> {
  let response: Response
  let body: unknown
  try {
    response = await fetch('/api/answers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dataset_id: datasetId, question }),
      signal: AbortSignal.any([signal, AbortSignal.timeout(TIMEOUT_MS)]),
    })
  } catch {
    return { ok: false, problem: UNREACHABLE }
  }
  try {
    body = await response.json()
  } catch {
    return { ok: false, problem: UNREADABLE }
  }
  if (response.ok && isAnswer(body)) return { ok: true, answer: body }
  if (!response.ok && isProblem(body)) return { ok: false, problem: body }
  return { ok: false, problem: UNREADABLE }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isProblem(value: unknown): value is Problem {
  return isRecord(value) && typeof value.message === 'string' && typeof value.fix === 'string'
}

function isAnswer(value: unknown): value is Answer {
  return (
    isRecord(value) &&
    typeof value.question === 'string' &&
    typeof value.first_sql === 'string' &&
    typeof value.reason === 'string' &&
    LABELS.some((label) => label === value.label) &&
    (value.currency === null ||
      (typeof value.currency === 'string' && /^[A-Z]{3}$/.test(value.currency))) &&
    Array.isArray(value.columns) &&
    Array.isArray(value.rows) &&
    value.rows.every(Array.isArray)
  )
}
