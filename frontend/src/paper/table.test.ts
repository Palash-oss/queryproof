import { describe, expect, it } from 'vitest'
import type { Cell } from '../api'
import { cellsToCsv } from '../data/cells'
import { result } from '../test/server'
import { findRepeats, nextSort, sortRows, toCsv } from './table'

const column = (rows: Cell[][]) => rows.map((row) => row[0])

describe('sorting', () => {
  const rows: Cell[][] = [[10], [null], [9], [100], [null]]

  it('keeps blanks last in both directions', () => {
    expect(column(sortRows(rows, { column: 0, direction: 1 }))).toEqual([9, 10, 100, null, null])
    expect(column(sortRows(rows, { column: 0, direction: -1 }))).toEqual([100, 10, 9, null, null])
  })

  it('goes up, down, then back to the order of the query', () => {
    const up = nextSort(null, 2)
    const down = nextSort(up, 2)
    expect(up).toEqual({ column: 2, direction: 1 })
    expect(down).toEqual({ column: 2, direction: -1 })
    expect(nextSort(down, 2)).toBeNull()
    expect(sortRows(rows, null)).toBe(rows)
  })
})

describe('exporting', () => {
  const lines = (values: Cell[]) =>
    toCsv(result({ value: 'text' }, values.map((v) => [v])))
      .split('\r\n')
      .slice(1)

  it('stops a spreadsheet from running text as a formula', () => {
    expect(lines(['=1+1', '+91 98', '-5', '@name', '\tx'])).toEqual([
      "'=1+1",
      "'+91 98",
      "'-5",
      "'@name",
      "'\tx",
    ])
    expect(toCsv(result({ '=cmd()': 'text' }, []))).toBe("'=cmd()")
  })

  it('leaves real numbers alone, and quotes what needs it', () => {
    expect(lines([-5, 1234.5, null, true])).toEqual(['-5', '1234.5', '', 'true'])
    expect(lines(['a,b', 'say "hi"', '=A1,B1'])).toEqual([
      '"a,b"',
      '"say ""hi"""',
      '"\'=A1,B1"',
    ])
  })
})

it('turns cells copied from a spreadsheet into CSV', () => {
  expect(cellsToCsv('id\tname\r\n1\t"two\nlines"\r\n2\ta,b\r\n\r\n')).toBe(
    'id,name\n1,"two\nlines"\n2,"a,b"',
  )
})

describe('double-count evidence', () => {
  const columns = [
    { name: 'times_counted', type: 'number' },
    { name: 'id', type: 'number' },
    { name: 'i.id', type: 'number' },
  ] as const

  it('brackets each row that a join repeated', () => {
    const rows = [
      [3, 1, 10],
      [3, 1, 11],
      [3, 1, 12],
      [2, 2, 13],
      [2, 2, 14],
    ]
    expect(findRepeats([...columns], rows)).toEqual([
      'first',
      'middle',
      'last',
      'even-first',
      'even-last',
    ])
  })

  it('leaves other evidence alone', () => {
    expect(findRepeats([{ name: 'id', type: 'number' }], [[1], [1]])).toBeNull()
  })
})
