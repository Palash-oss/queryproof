import { describe, expect, it } from 'vitest'
import { currencyFor, formatCell, formatNumber, withoutFences } from './format'

describe('numbers', () => {
  it('uses Indian grouping, and a sign only when the currency is known', () => {
    expect(formatNumber(1234567.5, 'INR')).toBe('₹12,34,567.50')
    expect(formatNumber(832054)).toBe('8,32,054')
  })

  it('leaves ids and years alone', () => {
    expect(formatCell(12345, 'customer_id')).toBe('12345')
    expect(formatCell(2026, 'year')).toBe('2026')
    expect(formatCell(12345, 'paid')).toBe('12,345')
  })
})

describe('which columns are money', () => {
  it.each([
    ['sales', 'SELECT SUM(total) AS sales', 'INR'],
    ['sum(o.total)', 'SELECT SUM(o.total) FROM orders o', 'INR'],
    ['count(o.total)', 'SELECT COUNT(o.total) FROM orders o', null],
    ['total_orders', 'SELECT COUNT(id) AS total_orders', null],
    ['total', 'SELECT COUNT(*) AS total FROM orders', null],
    ['customers', 'SELECT COUNT(id) AS customers', null],
  ])('%s in "%s" gives %s', (column, sql, currency) => {
    expect(currencyFor(column, sql, 'INR')).toBe(currency)
    expect(currencyFor(column, sql, null)).toBeNull()
  })
})

it('takes SQL out of code fences', () => {
  expect(withoutFences('Here you go:\n```sql\nSELECT 1\n```\nHope it helps')).toBe('SELECT 1')
  expect(withoutFences('  SELECT 1 ')).toBe('SELECT 1')
})
