import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode } from 'react'
import { describe, expect, it, vi } from 'vitest'
import type { Answer, Definition, Measure } from './api'
import { App } from './App'
import {
  eventsFor,
  myFiles,
  openStream,
  problem,
  result,
  sampleShop,
  startServer,
  streamOf,
  verified,
  wrong,
} from './test/server'

function openPage(path: string) {
  history.replaceState(null, '', path)
  return render(<App />, { wrapper: StrictMode })
}

const button = (name: string | RegExp) => screen.findByRole('button', { name })
const paper = (name: string | RegExp = 'What are our total sales?') =>
  screen.findByRole('region', { name })
const answerWith = (more: Partial<Answer>) => () =>
  streamOf(eventsFor({ ...verified, ...more }))

/** Gives one item each time it's called. */
function inOrder<T>(items: T[]): () => T {
  const left = [...items]
  return () => {
    const item = left.shift()
    if (item === undefined) throw new Error('Asked for more than the test expected')
    return item
  }
}

describe('the home page', () => {
  it('strikes out the wrong number beside the right one, without a click', async () => {
    const server = startServer()
    openPage('/')
    const sheet = await paper()
    const struck = await within(sheet).findByText('₹19,40,358')
    expect(struck.tagName).toBe('S')
    expect(within(sheet).getByText('₹8,32,054')).toBeVisible()
    expect(within(sheet).getByText('Verified')).toBeVisible()
    expect(server.calls('POST /api/answers').map((c) => c.body)).toEqual([
      { dataset_id: 'sample', question: 'What are our total sales?' },
    ])
  })

  it('never says that an AI just wrote a prewritten query', async () => {
    startServer()
    openPage('/')
    expect(await screen.findByText(/^Written in advance/)).toBeVisible()
    expect(screen.queryByText(/An AI wrote/)).not.toBeInTheDocument()
  })
})

describe('watching one order become three', () => {
  const openDemo = async () => {
    openPage('/')
    return screen.findByRole('region', { name: 'Watch one order become three' })
  }

  it('is there at once, even when the server never answers', async () => {
    const never = () => new Promise<Response>(() => undefined)
    const server = startServer({ 'GET /api/datasets': never, 'POST /api/answers': never })
    const demo = await openDemo()
    expect(within(demo).getByText('₹19,40,358').tagName).toBe('S')
    expect(within(demo).getByText('₹8,32,054')).toBeVisible()
    expect(within(demo).getByText('Verified')).toBeVisible()
    expect(screen.getByText('no cost')).toBeVisible()
    expect(server.calls('GET /api/answers/:id/evidence/:check')).toEqual([])
  })

  it('can be stepped through', async () => {
    startServer()
    const demo = await openDemo()
    await userEvent.click(within(demo).getByRole('button', { name: /^Step 3/ }))
    expect(within(demo).getByText(/too much/)).toBeVisible()
    expect(within(demo).queryByText('₹8,32,054')).not.toBeInTheDocument()
    await userEvent.click(within(demo).getByRole('button', { name: 'Next' }))
    expect(within(demo).getByText(/218 orders became 437 rows/)).toBeVisible()
  })
})

describe('asking from the home page', () => {
  it('takes the question to Ask and answers it there', async () => {
    const server = startServer()
    openPage('/')
    await userEvent.type(await screen.findByLabelText('Ask the sample shop'), 'Sales by city{Enter}')
    await waitFor(() => {
      expect(location.pathname).toBe('/ask')
    })
    expect(server.calls('POST /api/answers').at(-1)?.body).toEqual({
      dataset_id: 'sample',
      question: 'Sales by city',
    })
    expect(await screen.findByLabelText('Your question')).toHaveValue('Sales by city')
  })

  it('waits for the data when it is asked too early', async () => {
    let send: (response: Response) => void = () => undefined
    const server = startServer({
      'GET /api/datasets': () =>
        new Promise<Response>((resolve) => {
          send = resolve
        }),
    })
    openPage('/')
    await userEvent.type(await screen.findByLabelText('Ask the sample shop'), 'Sales by city{Enter}')
    expect(location.pathname).toBe('/')
    send(Response.json([sampleShop]))
    await waitFor(() => {
      expect(location.pathname).toBe('/ask')
    })
    expect(server.calls('POST /api/answers').at(-1)?.body).toEqual({
      dataset_id: 'sample',
      question: 'Sales by city',
    })
  })
})

describe('breaking a number down', () => {
  const byCity = {
    words: 'by customer city',
    question: 'Total sales by customer city',
    choice: {
      how: 'total',
      table: 'orders',
      column: 'total',
      group: { table: 'customers', column: 'city' },
      filter: null,
    },
  }

  it('offers the splits the server knows, and asks for the one chosen', async () => {
    const server = startServer({
      'GET /api/answers/:id/breakdowns': () => Response.json([byCity]),
    })
    openPage('/ask')
    await userEvent.click(await button('What are our total sales?'))
    await userEvent.click(await button('by customer city'))
    expect(server.calls('POST /api/answers').at(-1)?.body).toEqual({
      dataset_id: 'sample',
      build: byCity.choice,
    })
    expect(await paper('Total sales by customer city')).toBeVisible()
  })

  it('is left out when there is nothing to offer, or for pasted SQL', async () => {
    const server = startServer({
      'POST /api/answers': answerWith({ kind: 'sql', question: null }),
    })
    openPage('/ask')
    await userEvent.click(await button('What are our total sales?'))
    await within(await paper()).findByText('Verified')
    expect(screen.queryByRole('group', { name: 'Break it down' })).not.toBeInTheDocument()
    expect(server.calls('GET /api/answers/:id/breakdowns')).toEqual([])
  })
})

describe('Find', () => {
  it('opens with Ctrl K, and goes to what is chosen', async () => {
    startServer()
    openPage('/ask')
    await button('What are our total sales?')
    await userEvent.keyboard('{Control>}k{/Control}')
    const box = await screen.findByRole('combobox', {}, { timeout: 10_000 })
    await userEvent.type(box, 'defin')
    await screen.findByRole('option', { name: /Definitions/ })
    await userEvent.keyboard('{Enter}')
    await waitFor(() => {
      expect(location.pathname).toBe('/definitions')
    })
  }, 20_000)
})

describe('finding an earlier answer', () => {
  const past = (id: string, question: string, label: string) => ({
    id,
    dataset_id: 'sample',
    dataset_name: 'Sample shop',
    question,
    sql: null,
    label,
    created_at: '2026-12-30T10:00:00Z',
  })

  it('searches the words and filters by label', async () => {
    startServer({
      'GET /api/answers': () =>
        Response.json([
          past('1', 'Total sales', 'verified'),
          past('2', 'Sales in June', 'check_this'),
          past('3', 'Number of orders', 'verified'),
        ]),
    })
    openPage('/history')
    await userEvent.type(await screen.findByLabelText('Search your answers'), 'sales')
    expect(screen.queryByText('Number of orders')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Check this' }))
    expect(screen.getByText('Sales in June')).toBeVisible()
    expect(screen.queryByText('Total sales')).not.toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Search your answers'), ' zzz')
    expect(screen.getByText('No answer matches that.')).toBeVisible()
  })
})

describe('the working paper', () => {
  it('names each step, fills in the checks, and holds the number back until the end', async () => {
    const stream = openStream()
    startServer({ 'POST /api/answers': () => stream.response })
    openPage('/ask')
    await userEvent.click(await button('What are our total sales?'))
    const sheet = await paper()
    expect(within(sheet).getByText('Getting started…')).toBeVisible()

    stream.send(['reading', { step: 'Writing the query' }])
    expect(await within(sheet).findByText('Writing the query…')).toBeVisible()
    stream.send(['checks', { checks: wrong.checks, result: wrong.result }])
    expect(await within(sheet).findByText('Nothing counted twice')).toBeVisible()
    expect(within(sheet).queryByText(/19,40,358/)).not.toBeInTheDocument()
    expect(within(sheet).queryByRole('button', { name: /Show these rows/ })).toBeNull()

    stream.send(['done', verified])
    stream.end()
    expect(await within(sheet).findByText('₹8,32,054')).toBeVisible()
    expect(within(sheet).getByRole('status', { name: 'Progress' })).toHaveTextContent('₹8,32,054. Verified.')
  })

  it('underlines the count that went wrong, and opens the rows under that finding', async () => {
    const server = startServer()
    openPage('/')
    const sheet = await paper()
    const underlined = await within(sheet).findByText('became 437 rows')
    expect(underlined.tagName).toBe('EM')

    const line = underlined.closest('li') as HTMLElement
    expect(within(line).getByRole('img', { name: 'Problem' })).toBeVisible()
    const toggle = within(line).getByRole('button', { name: /Show these rows/ })
    await userEvent.click(toggle)
    const rows = await within(line).findByRole('table')
    expect(within(rows).getByText('delivered')).toBeVisible()
    expect(within(rows).getByText('blank')).toBeVisible()
    expect(server.calls('GET /api/answers/:id/evidence/:check').at(-1)?.path).toBe(
      '/api/answers/a1/evidence/counted_twice?offset=0&limit=100',
    )

    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    await userEvent.click(toggle)
    expect(within(line).queryByRole('table')).not.toBeInTheDocument()
  })

  it('gets the next rows on request, after the ones it has', async () => {
    const pages = [
      { ...result({ id: 'number' }, [[1], [2]]), truncated: true },
      result({ id: 'number' }, [[3]]),
    ]
    const server = startServer({
      'GET /api/answers/:id/evidence/:check': () => Response.json(pages.shift()),
    })
    openPage('/ask')
    await userEvent.click(await button('What are our total sales?'))
    const toggles = await screen.findAllByRole('button', { name: /Show these rows/ })
    await userEvent.click(inOrder(toggles)())
    await userEvent.click(await button('Show more rows'))
    expect(await screen.findByText('3 rows')).toBeVisible()
    expect(server.calls('GET /api/answers/:id/evidence/:check')[1]?.path).toContain('offset=2')
    expect(screen.queryByRole('button', { name: 'Show more rows' })).not.toBeInTheDocument()
  })

  it('runs the corrected query and puts it in the editor, only when asked', async () => {
    const server = startServer({
      'POST /api/answers': answerWith({
        kind: 'sql',
        question: null,
        written_by: 'person',
        second: null,
        label: 'check_this',
        reason: "This is a suggested correction, so confirm it's what you meant.",
      }),
    })
    openPage('/test')
    await userEvent.click(await button(/Count some orders twice/))
    const sheet = await paper('Your query')
    expect(await within(sheet).findByText('Suggested correction')).toBeVisible()
    expect(within(sheet).getByText('Check this')).toBeVisible()
    expect(within(sheet).getByText(/JOIN order_items/, { selector: '.removed' })).toBeVisible()
    const before = server.calls('POST /api/answers').length

    await userEvent.click(within(sheet).getByRole('button', { name: 'Use the corrected query' }))
    await waitFor(() => {
      expect(server.calls('POST /api/answers')[before]?.body).toEqual({
        dataset_id: 'sample',
        sql: 'SELECT SUM(o.total) AS sales\nFROM orders o',
      })
    })
    const editor = await screen.findByRole('textbox', { name: 'SQL editor' })
    expect(editor).toHaveTextContent('SELECT SUM(o.total) AS salesFROM orders o')
  })

  it('shows two results side by side when the queries disagree', async () => {
    const cities = (a: number, b: number) =>
      result({ city: 'text', sales: 'number' }, [
        ['Pune', a],
        ['Delhi', b],
      ])
    startServer({
      'POST /api/answers': answerWith({
        first: { ...wrong, correction: null, result: cities(500, 400) },
        second: { sql: 'SELECT 2', result: cities(250, 100), agrees: false },
        label: 'check_this',
        reason: 'A second query gave different numbers.',
      }),
    })
    openPage('/')
    expect(await screen.findByRole('img', { name: /First query. Pune: ₹500/ })).toBeVisible()
    expect(screen.getByRole('img', { name: /Second query. Pune: ₹250/ })).toBeVisible()

    await userEvent.click(await button('Rows'))
    const rows = screen.getByRole('table', { name: 'Result' })
    await userEvent.click(within(rows).getByRole('button', { name: 'sales' }))
    expect(within(rows).getByRole('columnheader', { name: 'sales' })).toHaveAttribute(
      'aria-sort',
      'ascending',
    )
    expect(within(rows).getAllByRole('row')[1]).toHaveTextContent('Delhi')
  })

  it('draws only part of a long table, and says how long it is', async () => {
    const rows = Array.from({ length: 10_000 }, (_, i) => [i, 'x', 'y'])
    startServer({
      'POST /api/answers': answerWith({
        first: {
          ...wrong,
          correction: null,
          result: result({ n: 'number', a: 'text', b: 'text' }, rows),
        },
        second: null,
      }),
    })
    openPage('/')
    const grid = await screen.findByRole('table', { name: 'Result' })
    expect(grid).toHaveAttribute('aria-rowcount', '10001')
    expect(within(grid).getAllByRole('row').length).toBeLessThan(100)
  })

  it('says what is missing when the data has no answer', async () => {
    startServer({
      'POST /api/answers': answerWith({
        outcome: 'refused',
        first: null,
        second: null,
        label: 'cant_answer',
        reason: "Your data has sales but no costs, so profit can't be worked out.",
        add: 'Add a column with what each item cost you, then ask again.',
      }),
    })
    openPage('/ask')
    await userEvent.click(await button('What was our profit?'))
    const sheet = await paper('What was our profit?')
    expect(await within(sheet).findByText("Can't answer")).toBeVisible()
    expect(within(sheet).getByText(/no costs/, { selector: '.why' })).toBeVisible()
    expect(within(sheet).getByText(/Add a column/)).toBeVisible()
    expect(within(sheet).queryByText('Show the SQL')).not.toBeInTheDocument()
  })

  it('asks which meaning is wanted, and answers with the choice', async () => {
    const replies = [
      answerWith({
        outcome: 'unclear',
        first: null,
        second: null,
        label: null,
        ask: 'Best by what?',
        choices: ['Total sales', 'Number of orders'],
      }),
      answerWith({}),
    ]
    const next = inOrder(replies)
    const server = startServer({ 'POST /api/answers': () => next()() })
    openPage('/ask')
    await userEvent.type(
      await screen.findByRole('textbox', { name: 'Your question' }),
      'Who is best?{Enter}',
    )
    expect(await screen.findByText('Best by what?', { selector: '.why' })).toBeVisible()
    await userEvent.click(await button('Total sales'))
    expect(await screen.findByText('₹8,32,054')).toBeVisible()
    expect(server.calls('POST /api/answers')[1]?.body).toEqual({
      dataset_id: 'sample',
      question: 'Who is best?',
      choice: 'Total sales',
    })
  })

  it('shows what was stopped and why', async () => {
    startServer({
      'POST /api/answers': answerWith({
        kind: 'sql',
        first: {
          sql: 'DELETE FROM orders',
          checks: [
            {
              id: 'only_reads',
              name: 'Only reads data',
              state: 'stopped',
              finding: 'This would delete rows.',
              counts: {},
              has_evidence: false,
            },
          ],
          result: null,
          error: null,
          correction: null,
        },
        second: null,
        label: 'cant_answer',
        reason: 'This would delete rows, so it was never run.',
      }),
    })
    openPage('/')
    expect(await screen.findByText('Stopped', { selector: 'b' })).toBeVisible()
    expect(screen.getByRole('img', { name: 'Stopped' })).toBeVisible()
  })
})

describe('a question read by rules', () => {
  const byRules = { written_by: 'rules', understood: 'Total sales by city' } as const

  it('says how it was read, and that no AI was used', async () => {
    startServer({ 'POST /api/answers': answerWith(byRules) })
    openPage('/ask')
    await userEvent.click(await button('What are our total sales?'))
    const sheet = await paper()
    expect((await within(sheet).findByText('Total sales by city')).closest('p')).toHaveTextContent(
      'Read as: Total sales by city. No AI was used.',
    )
    expect(within(sheet).queryByText(/An AI wrote/)).not.toBeInTheDocument()
  })
})

describe('keeping an answer', () => {
  it('copies a link, and says that it only opens in this browser', async () => {
    startServer()
    openPage('/ask')
    const user = userEvent.setup()
    await user.click(await button('What are our total sales?'))
    await user.click(await button('Copy link'))
    expect(await screen.findByText(/opens in this browser only/)).toBeVisible()
    expect(await navigator.clipboard.readText()).toBe(`${location.origin}/answers/a1`)
  })
})

describe('when it goes wrong', () => {
  it('says when the connection was lost, and trying again works', async () => {
    const cut = streamOf([['reading', { step: 'Writing the query' }]])
    const replies = [cut, streamOf(eventsFor(verified))]
    startServer({ 'POST /api/answers': inOrder(replies) })
    openPage('/ask')
    await userEvent.click(await button('What are our total sales?'))
    const sheet = await paper()
    expect(
      await within(sheet).findByText('The connection was lost before the answer was finished.'),
    ).toBeVisible()
    await userEvent.click(within(sheet).getByRole('button', { name: 'Try again' }))
    expect(await within(sheet).findByText('₹8,32,054')).toBeVisible()
    expect(within(sheet).getByRole('heading', { level: 2 })).toHaveFocus()
  })

  it("shows the server's own message and fix", async () => {
    startServer({
      'POST /api/answers': () =>
        streamOf([['error', { code: 'ai_limit', message: 'The AI is busy.', fix: 'Use menus.' }]]),
    })
    openPage('/')
    const sheet = await paper()
    expect(await within(sheet).findByText('The AI is busy.')).toBeVisible()
    expect(within(sheet).getByText('Use menus.')).toBeVisible()
  })

  it('never lets an older answer replace a newer one', async () => {
    const old = openStream()
    const replies = [old.response, streamOf(eventsFor(verified))]
    startServer({ 'POST /api/answers': inOrder(replies) })
    openPage('/ask')
    await userEvent.click(await button('Which city sold the most?'))
    await userEvent.click(await button('What are our total sales?'))
    expect(await screen.findByText('₹8,32,054')).toBeVisible()
    old.send(['reading', { step: 'Too late' }])
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(screen.queryByText(/Too late/)).not.toBeInTheDocument()
  })

  it('explains an unreachable server and an unreadable one', async () => {
    startServer({
      'GET /api/datasets': () => new Response('<h1>Bad gateway</h1>', { status: 502 }),
      'GET /api/answers': () => Promise.reject(new TypeError('Failed to fetch')),
    })
    openPage('/data')
    expect(await screen.findByText(/reply couldn't be read/)).toBeVisible()
    await userEvent.click(screen.getByRole('link', { name: 'History' }))
    expect(await screen.findByText(/can't reach the server/)).toBeVisible()
  })
})

describe('without an AI', () => {
  it('says so on Ask, and points to what still works', async () => {
    startServer({
      'GET /api/status': () => Response.json({ ai_available: false, build_commit: null, max_upload_bytes: 4_000_000 }),
    })
    openPage('/ask')
    expect(await screen.findByText(/No AI is connected/)).toHaveTextContent(
      /Common questions still work.*Choose from menus and Check my SQL/,
    )
  })
})

it('still suggests questions for my own files', async () => {
  sessionStorage.setItem('queryproof.dataset', 'mine')
  startServer({
    'GET /api/status': () => Response.json({ ai_available: false, build_commit: null, max_upload_bytes: 4_000_000 }),
    'GET /api/datasets': () => Response.json([sampleShop, myFiles]),
  })
  openPage('/ask')
  expect(await screen.findByRole('button', { name: 'What are our total sales?' })).toBeVisible()
})

describe('asking from menus', () => {
  const measures: Measure[] = [
    {
      how: 'total',
      table: 'orders',
      column: 'total',
      words: 'total in orders',
      groups: [{ table: 'customers', column: 'city', words: 'city in customers' }],
      filters: [
        { table: 'orders', column: 'total', type: 'number', words: 'total', values: [] },
        { table: 'orders', column: 'status', type: 'text', words: 'status', values: ['new'] },
      ],
    },
    { how: 'count', table: 'orders', column: null, words: 'orders', groups: [], filters: [] },
  ]

  it('sends the choices, with a number as a number', async () => {
    const server = startServer({
      'GET /api/datasets/:id/menus': () => Response.json({ measures }),
    })
    openPage('/ask?mode=menus')
    await userEvent.selectOptions(await screen.findByLabelText('for each'), 'city in customers')
    await userEvent.selectOptions(screen.getByLabelText('only where'), 'total')
    await userEvent.selectOptions(screen.getByLabelText('How to compare'), 'is above')
    const value = screen.getByLabelText('Value')
    await userEvent.type(value, 'lots')
    await userEvent.click(await button('Get the answer'))
    expect(screen.getByRole('alert')).toHaveTextContent('the value must be a number')
    expect(server.calls('POST /api/answers')).toHaveLength(0)

    await userEvent.clear(value)
    await userEvent.type(value, '500')
    await userEvent.click(await button('Get the answer'))
    expect(server.calls('POST /api/answers')[0]?.body).toEqual({
      dataset_id: 'sample',
      build: {
        how: 'total',
        table: 'orders',
        column: 'total',
        group: { table: 'customers', column: 'city' },
        filter: { table: 'orders', column: 'total', op: '>', value: 500 },
      },
    })
  })

  it('can keep only the highest groups', async () => {
    const server = startServer({ 'GET /api/datasets/:id/menus': () => Response.json({ measures }) })
    openPage('/ask?mode=menus')
    await userEvent.selectOptions(await screen.findByLabelText('for each'), 'city in customers')
    await userEvent.selectOptions(screen.getByLabelText('showing'), 'only the highest 5')
    await userEvent.click(await button('Get the answer'))
    expect(server.calls('POST /api/answers')[0]?.body).toMatchObject({
      build: { top: 5, highest: true },
    })
  })
})

describe('which data is used', () => {
  it('can be changed from any page when there is more than one', async () => {
    startServer({ 'GET /api/datasets': () => Response.json([sampleShop, myFiles]) })
    openPage('/definitions')
    const data = await screen.findByRole('combobox', { name: 'Data to ask about' })
    expect(data).toHaveValue('sample')
    await userEvent.selectOptions(data, 'my_orders')
    expect(sessionStorage.getItem('queryproof.dataset')).toBe('mine')
    expect(await screen.findByText('No definitions yet.')).toBeVisible()
  })
})

describe('data', () => {
  const file = new File(['a,b\n1,2'], 'my_orders.csv', { type: 'text/csv' })

  it('adds files, checks them, and deletes them on request', async () => {
    const server = startServer({
      'POST /api/datasets': () => Response.json(myFiles),
      'DELETE /api/datasets/:id': () => new Response(null, { status: 204 }),
      'GET /api/datasets/:id/file-check': () =>
        Response.json([
          {
            kind: 'mixed_spelling',
            table: 'my_orders',
            column: 'city',
            finding: '“Mumbai” and “mumbai” will be treated as different.',
            counts: {},
            repair: null,
          },
        ]),
      'GET /api/datasets/:id/file-check/:index/evidence': () =>
        Response.json(result({ written_as: 'text' }, [['mumbai']])),
    })
    openPage('/data')
    await screen.findByText('1 thing that could make a number wrong.')
    await userEvent.upload(screen.getByLabelText('Add CSV', { selector: 'input' }), file)

    expect(await screen.findByText(/Added 1 file.*day\/month\/year/)).toBeVisible()
    const sent = server.calls('POST /api/datasets')[0]?.body as FormData
    expect((sent.getAll('files')[0] as File).name).toBe('my_orders.csv')
    expect(screen.getByRole('heading', { name: /my_orders/ })).toBeVisible()
    expect(await screen.findByText('Mixed spelling in city')).toBeVisible()
    await userEvent.click(await button(/Show these rows/))
    expect(await screen.findByText('mumbai')).toBeVisible()
    expect(sessionStorage.getItem('queryproof.dataset')).toBe('mine')

    await userEvent.click(await button('Delete now'))
    expect(await screen.findByText(/Your files are deleted\./)).toBeVisible()
    expect(screen.getByRole('heading', { name: /customers/ })).toBeVisible()
  })

  it('fixes every row behind a finding with one click, and checks the file again', async () => {
    sessionStorage.setItem('queryproof.dataset', 'mine')
    let isFixed = false
    const finding = {
      kind: 'total_row',
      table: 'my_orders',
      column: null,
      finding: '1 row looks like a total of other rows.',
      counts: { rows: 1 },
      repair: 'Delete this row',
    }
    const blanks = { ...finding, kind: 'blanks', column: 'amount', repair: null }
    const server = startServer({
      'GET /api/datasets': () => Response.json([sampleShop, myFiles]),
      'GET /api/datasets/:id/file-check': () => Response.json(isFixed ? [] : [finding, blanks]),
      'POST /api/datasets/:id/repairs': () => {
        isFixed = true
        return Response.json({
          ...myFiles,
          notes: [...myFiles.notes, 'Deleted 1 total row from my_orders.'],
        })
      },
    })
    openPage('/data')
    await userEvent.click(await button(/^Delete this row/))
    expect(await screen.findByText('Deleted 1 total row from my_orders.')).toBeVisible()
    expect(await screen.findByText(/^Nothing suspicious found/)).toBeVisible()
    expect(server.calls('POST /api/datasets/:id/repairs').map((c) => c.body)).toEqual([
      { kind: 'total_row', table: 'my_orders', column: null },
    ])
  })

  it('says plainly when a file is clean', async () => {
    startServer()
    openPage('/data')
    expect(
      await screen.findByText(/^Nothing suspicious found/),
    ).toBeVisible()
  })

  it('says why a file could not be used', async () => {
    startServer({
      'POST /api/datasets': () =>
        problem(422, 'bad_file', 'my_orders.csv has no rows.', 'Add a row under the header.'),
    })
    openPage('/data')
    await userEvent.upload(await screen.findByLabelText('Add CSV', { selector: 'input' }), file)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'my_orders.csv has no rows. Add a row under the header.',
    )
  })

  it('goes back to the sample shop when the files are gone', async () => {
    sessionStorage.setItem('queryproof.dataset', 'mine')
    startServer()
    openPage('/ask')
    expect(await screen.findByText(/Your files were deleted/)).toBeVisible()
    expect(screen.getByText('Sample shop')).toBeVisible()
  })

  it('looks inside a column', async () => {
    startServer({
      'GET /api/datasets/:id/columns/:table/:column': () =>
        Response.json({
          name: 'city',
          type: 'text',
          row_count: 60,
          blanks: 2,
          distinct: 5,
          lowest: 'Bengaluru',
          highest: 'mumbai',
          common: [{ value: 'Pune', count: 12 }],
        }),
    })
    openPage('/data')
    await userEvent.click(await button('city text'))
    const dialog = await screen.findByRole('dialog', { name: 'customers.city' })
    expect(await within(dialog).findByText('2 of 60 rows')).toBeVisible()
    expect(within(dialog).getByText('Pune').closest('li')).toHaveTextContent('12')
  })
})

describe('definitions', () => {
  it('switches one off, adds one and deletes one', async () => {
    const server = startServer({
      'PUT /api/datasets/:id/definitions': ({ body }) => Response.json(body),
    })
    const saved = () =>
      server.calls('PUT /api/datasets/:id/definitions').at(-1)?.body as Definition[]
    openPage('/definitions')
    const toggle = await screen.findByRole('checkbox', { name: 'Use sales' })
    await userEvent.click(toggle)
    await waitFor(() => {
      expect(toggle).not.toBeChecked()
    })
    expect(saved()).toMatchObject([{ word: 'sales', on: false }])

    await userEvent.type(screen.getByLabelText('Word'), 'big sales')
    await userEvent.selectOptions(screen.getByLabelText('Only rows where'), 'total')
    await userEvent.selectOptions(screen.getByLabelText('Compare'), 'is more than')
    await userEvent.type(screen.getByLabelText('Value'), '1000')
    await userEvent.click(await button('Add'))
    expect(await screen.findByRole('checkbox', { name: 'Use big sales' })).toBeChecked()
    expect(saved()[1]).toMatchObject({
      word: 'big sales',
      table: 'orders',
      column: 'total',
      rule: { column: 'total', op: '>', value: 1000 },
    })

    await userEvent.click(await button('Delete sales'))
    await waitFor(() => {
      expect(screen.queryByRole('checkbox', { name: 'Use sales' })).not.toBeInTheDocument()
    })
  })

  it('stays as it was when saving fails', async () => {
    startServer({
      'PUT /api/datasets/:id/definitions': () => problem(500, 'oops', "That couldn't be saved."),
    })
    openPage('/definitions')
    const toggle = await screen.findByRole('checkbox', { name: 'Use sales' })
    await userEvent.click(toggle)
    expect(await screen.findByRole('alert')).toHaveTextContent("couldn't be saved")
    expect(toggle).toBeChecked()
  })
})

describe('testing it', () => {
  it('checks SQL from another AI, without its code fences', async () => {
    const server = startServer()
    openPage('/test')
    expect(await screen.findByDisplayValue('Write one query')).toBeVisible()
    await userEvent.click(screen.getByLabelText('Then paste its SQL here'))
    await userEvent.paste('```sql\nSELECT 1\n```')
    await userEvent.click(await button('Check its answer'))
    await paper('Your query')
    expect(server.calls('POST /api/answers').at(-1)?.body).toEqual({
      dataset_id: 'sample',
      sql: 'SELECT 1',
    })
  })

  it('has six tricks, and says that the benchmark has not run', async () => {
    startServer()
    openPage('/test')
    expect(document.querySelectorAll('.tricks button')).toHaveLength(6)
    expect(await button(/Fool it.*gets past the checks/)).toBeVisible()
    expect(await screen.findByText('Not run yet.')).toBeVisible()
  })

  it('shows the scores, every miss, and who wrote the tests', async () => {
    startServer({
      'GET /api/benchmark': () =>
        Response.json({
          written_by: 'An AI agent',
          planted_mistakes: { caught: 4, total: 7 },
          with_checking: { right: 8, total: 9, right_verified: 5, wrong_verified: 1 },
          misses: [{ name: 'orders by region', what: 'Blanks disappear.', sql: 'SELECT 1' }],
        }),
    })
    openPage('/test')
    expect(await screen.findByText('4 of 7')).toBeVisible()
    expect(screen.getByText('Verified answers that were wrong')).toHaveTextContent('1 of 6')
    expect(screen.getByText(/An AI agent/)).toBeVisible()
    expect(screen.getByText('Blanks disappear.')).toBeVisible()
  })
})

describe('getting around', () => {
  it('goes to the question box when "/" is pressed, but not while typing', async () => {
    startServer()
    openPage('/definitions')
    await userEvent.type(await screen.findByLabelText('Word'), 'a/b')
    expect(location.pathname).toBe('/definitions')
    expect(screen.getByLabelText('Word')).toHaveValue('a/b')
    ;(document.activeElement as HTMLElement).blur()
    await userEvent.keyboard('/')
    expect(location.pathname).toBe('/ask')
    await waitFor(() => {
      expect(screen.getByRole('textbox', { name: 'Your question' })).toHaveFocus()
    })
  })

  it('opens and closes the menu used on small screens', async () => {
    startServer()
    openPage('/ask')
    const menu = await button('Menu')
    expect(menu).toHaveAttribute('aria-expanded', 'false')
    await userEvent.click(menu)
    expect(menu).toHaveAttribute('aria-expanded', 'true')
    await userEvent.keyboard('{Escape}')
    expect(menu).toHaveAttribute('aria-expanded', 'false')
  })

  it('keeps the first-visit guide closed once it has been closed', async () => {
    startServer()
    const { unmount } = openPage('/ask')
    await userEvent.click(await button(/Got it/))
    unmount()
    openPage('/ask')
    await screen.findByRole('textbox', { name: 'Your question' })
    expect(screen.queryByText('First time here?')).not.toBeInTheDocument()
  })

  it('has real addresses, page titles, and moves focus to the heading', async () => {
    startServer({
      'GET /api/answers': () =>
        Response.json([
          {
            id: 'a1',
            dataset_id: 'sample',
            dataset_name: 'Sample shop',
            question: verified.question,
            sql: null,
            label: 'verified',
            created_at: verified.created_at,
          },
        ]),
      'GET /api/answers/:id': () => Response.json(verified),
    })
    openPage('/ask')
    await screen.findByRole('heading', { name: 'What do you want to know?' })
    await new Promise((resolve) => setTimeout(resolve, 5))
    await userEvent.click(screen.getByRole('link', { name: 'History' }))
    expect(location.pathname).toBe('/history')
    expect(document.title).toBe('History · QueryProof')
    expect(screen.getByRole('heading', { name: 'History' })).toHaveFocus()

    await userEvent.click(await screen.findByRole('link', { name: /total sales.*Verified/ }))
    expect(location.pathname).toBe('/answers/a1')
    expect(await screen.findByText('₹8,32,054')).toBeVisible()

    history.back()
    expect(await screen.findByRole('heading', { name: 'History' })).toBeVisible()
  })

  it('has a page for an address that does not exist', () => {
    startServer()
    openPage('/nowhere')
    expect(screen.getByRole('heading', { name: "There's nothing here" })).toBeVisible()
  })

  it('prints with the evidence open', async () => {
    startServer()
    const print = vi.fn()
    vi.stubGlobal('print', print)
    openPage('/')
    await userEvent.click(await screen.findByText('Show the SQL'))
    await userEvent.click(await button('Print or save as PDF'))
    await waitFor(() => {
      expect(print).toHaveBeenCalled()
    })
    expect(screen.getAllByRole('button', { name: /Hide these rows/ })).toHaveLength(2)
  })
})
