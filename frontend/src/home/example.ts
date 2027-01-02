import type { Answer, Cell, ColumnProfile, Result } from '../api'
import { readAnswer } from '../paper/reading'
import saved from './example.json'

interface Saved {
  answer: Omit<Answer, 'id' | 'ms' | 'created_at'>
  counted_twice: Result
  left_out: Result
  spelling: string
  city: ColumnProfile
  order_date: ColumnProfile
  status: ColumnProfile
  order_columns: string[]
}

/** What the sample shop really answered, saved by `queryproof.home_example`, so that the page has
    it at once. A backend test fails when it no longer matches. */
export const EXAMPLE = saved as unknown as Saved
export const EXAMPLE_ANSWER: Answer = { ...EXAMPLE.answer, id: 'example', ms: 0, created_at: '' }

/** One real order that a join repeated, read from the rows behind the "counted twice" problem. */
export interface RepeatedOrder {
  id: string
  total: number
  /** What each repeated row was joined to, such as "Storage". One for every repeat. */
  items: string[]
}

/** The first order that was repeated three times, or failing that, any that was repeated. */
export function findRepeatedOrder(result: Result): RepeatedOrder | null {
  const at = (name: string) => result.columns.findIndex((column) => column.name === name)
  const [times, id, total, item] = [at('times_counted'), at('id'), at('total'), at('i.category')]
  if ([times, id, total, item].includes(-1)) return null

  const orders = new Map<Cell, Cell[][]>()
  for (const row of result.rows) {
    const key = row[id] ?? null
    orders.set(key, [...(orders.get(key) ?? []), row])
  }
  const complete = [...orders.values()].flatMap((rows): RepeatedOrder[] => {
    const amount = rows[0]?.[total]
    // The last order may be cut off by the page of rows.
    if (typeof amount !== 'number' || rows.length < 2 || rows.length > 4) return []
    if (rows[0]?.[times] !== rows.length) return []
    return [
      { id: String(rows[0][id]), total: amount, items: rows.map((row) => String(row[item] ?? '')) },
    ]
  })
  const isVaried = (order: RepeatedOrder) => new Set(order.items).size === order.items.length
  return (
    complete.find((order) => order.items.length === 3 && isVaried(order)) ??
    complete.find((order) => order.items.length === 3) ??
    complete[0] ??
    null
  )
}

export interface WholeShop {
  wrong: string
  right: string
  /** What the check found, in its own words. */
  finding: string
  label: Answer['label']
  reason: string
}

/** The same mistake across every order. Null when this answer didn't have it. */
export function wholeShop(answer: Answer): WholeShop | null {
  const check = answer.first?.checks.find((c) => c.id === 'counted_twice' && c.state === 'problem')
  const number = answer.first && readAnswer(answer, answer.first).number
  if (!check || !number || number.wrong === null) return null
  return {
    wrong: number.wrong,
    right: number.right,
    finding: check.finding,
    label: answer.label,
    reason: answer.reason,
  }
}

const WORDS = ['none', 'one', 'two', 'three', 'four']
export const inWords = (n: number) => WORDS[n] ?? String(n)
