import { describe, expect, it } from 'vitest'
import { result } from '../test/server'
import { findRepeatedOrder } from './example'

const columns = { times_counted: 'number', id: 'number', total: 'number', 'i.category': 'text' } as const

describe('the repeated order on the home page', () => {
  it('prefers an order with three different items', () => {
    const rows = [
      [2, 4, 100, 'Kitchen'],
      [2, 4, 100, 'Kitchen'],
      [3, 9, 5380, 'Storage'],
      [3, 9, 5380, 'Lighting'],
      [3, 9, 5380, 'Bedding'],
    ]
    expect(findRepeatedOrder(result(columns, rows))).toEqual({
      id: '9',
      total: 5380,
      items: ['Storage', 'Lighting', 'Bedding'],
    })
  })

  it('leaves out an order that the page of rows cut short', () => {
    expect(findRepeatedOrder(result(columns, [[3, 9, 5380, 'Storage'], [3, 9, 5380, 'Lighting']]))).toBeNull()
  })

  it('invents nothing when no order was repeated', () => {
    expect(findRepeatedOrder(result({}, []))).toBeNull()
  })
})
