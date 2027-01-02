import { expect, it } from 'vitest'
import type { Answer } from '../api'
import { result, verified, wrong } from '../test/server'
import { asText } from './asText'

it('gives the number with its label and what was found', () => {
  const text = asText(verified, wrong)
  expect(text).toContain('What are our total sales?\n₹8,32,054\n')
  expect(text).toContain('Verified. ')
  expect(text).toContain('Found in the first query, and corrected:')
  expect(text).toContain('- 218 orders became 437 rows')
  expect(text).not.toContain('19,40,358')
})

it('never leaves the warning out', () => {
  const answer: Answer = { ...verified, kind: 'sql', label: 'check_this', reason: 'Read why.' }
  const text = asText(answer, { ...wrong, correction: null })
  expect(text).toContain('Check this. Read why.')
  expect(text).toContain('Found by the checks:')
})

it('gives no number for a query that was stopped', () => {
  const answer: Answer = { ...verified, label: 'cant_answer', reason: 'It was stopped.' }
  expect(asText(answer, wrong)).not.toMatch(/8,32,054|19,40,358/)
})

it('cuts a long result short, and says so', () => {
  const rows = Array.from({ length: 13 }, (_, i) => [`city ${String(i)}`, i])
  const first = { ...wrong, correction: null, result: result({ city: 'text', orders: 'number' }, rows) }
  const text = asText({ ...verified, second: null }, first)
  expect(text).toContain('city 9, 9')
  expect(text).not.toContain('city 10')
  expect(text).toContain('and 3 more rows')
})
