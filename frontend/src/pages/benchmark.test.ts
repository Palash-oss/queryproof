import { expect, it } from 'vitest'
import { readBenchmark } from './benchmark'

it('shows only the scores a run really has', () => {
  const run = readBenchmark({
    commit: 'abc1234def',
    planted_mistakes: { caught: 27, total: 30 },
    correct_queries: { false_alarms: 'none' },
    misses: [{ name: 'Worst city shown as best', what: 'Not caught', sql: 'SELECT 1' }, 7],
  })
  expect(run?.scores).toEqual([{ words: 'planted mistakes caught', got: 27, of: 30 }])
  expect(run?.misses).toHaveLength(1)
  expect(readBenchmark('soon')).toBeNull()
  expect(readBenchmark({})).toBeNull()
})
