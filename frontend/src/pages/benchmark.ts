/**
 * The published benchmark run. docs/CONTRACT.md doesn't fix its shape yet, so this reads it
 * carefully: a part that is missing or odd is left out, and never guessed.
 */
export interface BenchmarkRun {
  created_at: string | null
  commit: string | null
  model: string | null
  /** Who wrote the cases, so nobody takes them for hand-checked ones. */
  written_by: string | null
  scores: Score[]
  misses: Miss[]
}
export interface Score {
  words: string
  got: number
  of: number
}
export interface Miss {
  name: string
  /** What went wrong, in words. */
  what: string
  sql: string | null
}

const SCORES = [
  ['planted_mistakes', 'caught', 'planted mistakes caught'],
  ['correct_queries', 'false_alarms', 'false alarms on correct queries'],
  ['refusals', 'refused', 'questions correctly refused'],
  ['with_checking', 'right', 'questions right, with checking'],
  ['without_checking', 'right', 'questions right, without checking'],
] as const

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
const text = (value: unknown) => (typeof value === 'string' && value !== '' ? value : null)

/** Null when the reply isn't a benchmark run at all. */
export function readBenchmark(body: unknown): BenchmarkRun | null {
  if (!isRecord(body)) return null
  const scores: Score[] = []
  for (const [key, got, words] of SCORES) {
    const part = body[key]
    if (!isRecord(part)) continue
    const n = part[got]
    const of = part.total
    if (typeof n === 'number' && typeof of === 'number') scores.push({ words, got: n, of })
  }
  const checked = body.with_checking
  if (isRecord(checked)) {
    const { right_verified: right, wrong_verified: wrong } = checked
    if (typeof right === 'number' && typeof wrong === 'number')
      scores.push({ words: 'Verified answers that were wrong', got: wrong, of: right + wrong })
  }
  if (scores.length === 0) return null
  const misses = Array.isArray(body.misses) ? body.misses.filter(isRecord) : []
  return {
    created_at: text(body.created_at),
    commit: text(body.commit),
    model: text(body.model),
    written_by: text(body.written_by),
    scores,
    misses: misses.map((miss) => ({
      name: text(miss.name) ?? text(miss.question) ?? 'Unnamed',
      what: text(miss.what) ?? 'Missed',
      sql: text(miss.sql),
    })),
  }
}
