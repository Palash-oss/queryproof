import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Answer } from './api'
import { App } from './App'

const QUESTION = 'What are our total sales?'

const answer: Answer = {
  dataset_id: 'sample',
  dataset_name: 'Sample shop',
  question: QUESTION,
  first_sql: "SELECT SUM(o.total) AS sales\nFROM orders o\nWHERE o.status <> 'cancelled'",
  columns: ['sales'],
  rows: [[832054.0]],
  currency: 'INR',
  label: 'check_this',
  reason: "The checks aren't built yet, so nothing has tested this query.",
}

const json = (body: unknown, status = 200) => Promise.resolve(Response.json(body, { status }))
const withFigure = (value: number | string | null, more: Partial<Answer> = {}): Answer => ({
  ...answer,
  rows: [[value]],
  ...more,
})

const fetchMock = vi.fn<typeof fetch>()
beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

const askButton = () => screen.getByRole('button', { name: QUESTION })
const paper = () => screen.getByRole('region', { name: QUESTION })

describe('the answer', () => {
  it('is asked for on load, without a click', async () => {
    fetchMock.mockImplementation(() => json(answer))
    render(<App />)

    expect(await screen.findByText('₹8,32,054')).toBeVisible()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/answers')
    expect(init?.method).toBe('POST')
    expect(JSON.parse(init?.body as string)).toEqual({ dataset_id: 'sample', question: QUESTION })
  })

  it('shows whatever number the API sends', async () => {
    fetchMock.mockImplementation(() => json(withFigure(1234567.5)))
    render(<App />)
    expect(await screen.findByText('₹12,34,567.50')).toBeVisible()
    expect(screen.queryByText(/8,32,054/)).not.toBeInTheDocument()
  })

  it('has no currency sign when the currency is unknown', async () => {
    fetchMock.mockImplementation(() => json(withFigure(832054, { currency: null })))
    render(<App />)
    expect(await screen.findByText('8,32,054')).toBeVisible()
  })

  it.each([
    ['verified', 'Verified'],
    ['checks_passed', 'Checks passed'],
    ['check_this', 'Check this'],
    ['cant_answer', "Can't answer"],
  ] as const)('shows the trust label %s in words, with its reason', async (label, words) => {
    fetchMock.mockImplementation(() => json({ ...answer, label }))
    render(<App />)
    expect(await screen.findByText(words)).toBeVisible()
    expect(screen.getByText(answer.reason)).toBeVisible()
  })

  it('says so when the query gives no number', async () => {
    fetchMock.mockImplementation(() => json(withFigure(null)))
    render(<App />)
    expect(await screen.findByText("The query ran but didn't give a number.")).toBeVisible()
  })

  it('keeps the SQL closed until it is asked for', async () => {
    fetchMock.mockImplementation(() => json(answer))
    render(<App />)
    const summary = await screen.findByText('Show the SQL')
    const sql = within(paper()).getByText(/SELECT SUM/)
    expect(sql).not.toBeVisible()

    await userEvent.click(summary)
    expect(sql).toBeVisible()
    expect(sql.textContent).toBe(answer.first_sql)
  })

  it('is announced to screen readers', async () => {
    fetchMock.mockImplementation(() => json(answer))
    render(<App />)
    const live = screen.getByText('Running the query').closest('[aria-live=polite]')
    expect(live).not.toBeNull()
    expect(live).toContainElement(await screen.findByText('₹8,32,054'))
  })

  it('still arrives when React mounts the page twice in development', async () => {
    fetchMock.mockImplementation(() => json(answer))
    render(<App />, { wrapper: StrictMode })
    expect(await screen.findByText('₹8,32,054')).toBeVisible()
  })
})

describe('asking again', () => {
  it('says what it is doing, then shows the new answer', async () => {
    fetchMock.mockImplementationOnce(() => json(withFigure(100)))
    render(<App />)
    await screen.findByText('₹100')

    let reply: (r: Response) => void = () => undefined
    fetchMock.mockImplementationOnce(() => new Promise((resolve) => (reply = resolve)))
    await userEvent.click(askButton())
    expect(screen.getByText('Running the query')).toBeVisible()
    expect(screen.queryByText('₹100')).not.toBeInTheDocument()

    reply(Response.json(withFigure(200)))
    expect(await screen.findByText('₹200')).toBeVisible()
  })

  it('never lets a late, older answer replace a newer one', async () => {
    const replies: ((r: Response) => void)[] = []
    fetchMock.mockImplementation(() => new Promise((resolve) => replies.push(resolve)))
    render(<App />)
    await userEvent.click(askButton())
    expect(replies).toHaveLength(2)

    replies[1]?.(Response.json(withFigure(200)))
    expect(await screen.findByText('₹200')).toBeVisible()
    replies[0]?.(Response.json(withFigure(100)))
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(screen.getByText('₹200')).toBeVisible()
    expect(screen.queryByText('₹100')).not.toBeInTheDocument()
  })
})

describe('when it goes wrong', () => {
  it("shows the API's message and fix, and no number", async () => {
    fetchMock.mockImplementation(() =>
      json({ code: 'too_slow', message: 'The query took too long.', fix: 'Ask about fewer rows.' }, 503),
    )
    render(<App />)
    expect(await screen.findByText('The query took too long.')).toBeVisible()
    expect(screen.getByText('Ask about fewer rows.')).toBeVisible()
    expect(screen.queryByText(/₹/)).not.toBeInTheDocument()
    expect(screen.queryByText('Show the SQL')).not.toBeInTheDocument()
  })

  it('explains an unreachable server, and trying again by keyboard works', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    render(<App />)
    expect(await screen.findByText("We can't reach the server.")).toBeVisible()

    fetchMock.mockImplementation(() => json(answer))
    screen.getByRole('button', { name: 'Try again' }).focus()
    await userEvent.keyboard('{Enter}')
    expect(await screen.findByText('₹8,32,054')).toBeVisible()
    expect(screen.queryByText("We can't reach the server.")).not.toBeInTheDocument()
    // The button is gone, so focus moves to the paper and not back to the top of the page.
    expect(screen.getByRole('heading', { name: QUESTION })).toHaveFocus()
  })

  it.each([
    ['an error page', () => Promise.resolve(new Response('<h1>Bad gateway</h1>', { status: 502 }))],
    ['an empty failure', () => Promise.resolve(new Response(null, { status: 500 }))],
    ['an answer with parts missing', () => json({ question: QUESTION })],
    ['a label it does not know', () => json({ ...answer, label: 'probably_fine' })],
  ])('does not break on %s', async (_, reply) => {
    fetchMock.mockImplementation(reply)
    render(<App />)
    expect(await screen.findByText("The server didn't send back an answer.")).toBeVisible()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeVisible()
  })
})

it('offers only pages that exist', () => {
  fetchMock.mockImplementation(() => json(answer))
  render(<App />)
  const links = within(screen.getByRole('navigation')).getAllByRole('link')
  expect(links.map((link) => link.textContent)).toEqual(['Ask'])
  expect(links[0]).toHaveAttribute('aria-current', 'page')
})
