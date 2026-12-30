import { expect, it, vi } from 'vitest'

it('waits for the first reply, and its session cookie, before asking for more', async () => {
  vi.resetModules()
  const { getDatasets, getStatus, getHistory } = await import('./api')
  const replies: ((response: Response) => void)[] = []
  const fetchMock = vi.fn(() => new Promise<Response>((resolve) => replies.push(resolve)))
  vi.stubGlobal('fetch', fetchMock)

  const all = Promise.all([getDatasets(), getStatus(), getHistory()])
  await new Promise((resolve) => setTimeout(resolve, 5))
  expect(fetchMock).toHaveBeenCalledTimes(1)

  replies[0]?.(Response.json([]))
  await vi.waitFor(() => {
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })
  for (const reply of replies.slice(1)) reply(Response.json({}))
  await all
})
