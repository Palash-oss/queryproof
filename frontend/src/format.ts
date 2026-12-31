import type { Cell, ColumnType, TrustLabel } from './api'

export const LABEL_WORDS: Record<TrustLabel, string> = {
  verified: 'Verified',
  checks_passed: 'Checks passed',
  check_this: 'Check this',
  cant_answer: "Can't answer",
}

export const TYPE_WORDS: Record<ColumnType, string> = {
  text: 'text',
  number: 'number',
  date: 'date',
  yes_no: 'yes or no',
}

/** Indian digit grouping, with a currency sign only when the currency is known. */
export function formatNumber(value: number, currency: string | null = null): string {
  const isWhole = Number.isInteger(Number(value.toFixed(2)))
  return new Intl.NumberFormat('en-IN', {
    ...(currency !== null && { style: 'currency', currency }),
    minimumFractionDigits: currency !== null && !isWhole ? 2 : 0,
    maximumFractionDigits: 2,
  }).format(value)
}

/** One value as text. Ids and years are names, not amounts, so they get no digit grouping. */
export function formatCell(value: Cell, column = '', currency: string | null = null): string {
  if (value === null) return 'blank'
  if (typeof value === 'boolean') return value ? 'yes' : 'no'
  if (typeof value === 'string') return value
  if (/(^|_)id$|year/i.test(column)) return String(value)
  return formatNumber(value, currency)
}

const MONEY = /sales|total|amount|revenue|price|cost|value|paid|spend|spent|profit|income/i
const NOT_MONEY =
  /count|number|qty|quantity|percent|share|ratio|rows|days|year|(^|_)id$|(orders|items|customers)$/i

/** The dataset's currency, but only for a column that clearly holds money. */
export function currencyFor(column: string, sql: string, currency: string | null): string | null {
  if (currency === null || !MONEY.test(column) || NOT_MONEY.test(column)) return null
  const escaped = column.replace(/[^\w]/g, '\\$&')
  const isCount = new RegExp(`count\\s*\\([^)]*\\)\\s+(as\\s+)?"?${escaped}\\b`, 'i').test(sql)
  return isCount ? null : currency
}

/** "1 row", "2 rows". */
export function count(n: number, one: string, many = `${one}s`): string {
  return `${formatNumber(n)} ${n === 1 ? one : many}`
}

/** SQLite drops the time zone. Without one, the API means UTC. */
function readTime(iso: string): Date | null {
  const date = new Date(/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`)
  return Number.isNaN(date.getTime()) ? null : date
}

export function formatTime(iso: string): string {
  return (
    readTime(iso)?.toLocaleString('en-IN', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    }) ?? iso
  )
}

/** "Today", or a date such as "30 December 2026". */
export function formatDay(iso: string, now = new Date()): string {
  const date = readTime(iso)
  if (!date) return iso
  if (date.toDateString() === now.toDateString()) return 'Today'
  return date.toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })
}

/** A plain date from the data, such as "2026-05-31", as "31 May 2026". */
export function formatDate(day: string): string {
  const date = new Date(`${day.slice(0, 10)}T00:00:00`)
  if (Number.isNaN(date.getTime())) return day
  return date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

/** AI tools wrap SQL in ``` fences, often with a sentence around them. */
export function withoutFences(text: string): string {
  const fenced = /```[^\n`]*\n([\s\S]*?)(```|$)/.exec(text)
  return (fenced?.[1] ?? text.replace(/```/g, '')).trim()
}
