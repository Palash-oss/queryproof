import { describe, expect, it } from 'vitest'
import { readEvents, StreamStalled, type StreamEvent } from './sse'

function streamOf(bytes: Uint8Array, size: number) {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size))
      controller.close()
    },
  })
}

async function read(text: string, size = 1000): Promise<StreamEvent[]> {
  const events = []
  for await (const event of readEvents(streamOf(new TextEncoder().encode(text), size))) {
    events.push(event)
  }
  return events
}

const EVENTS = [
  { name: 'reading', data: '{"step":"Writing the query"}' },
  { name: 'done', data: '{"city":"मुंबई ₹ 😀"}' },
]
const write = (end: string) =>
  EVENTS.map((e) => `event: ${e.name}${end}data: ${e.data}${end}${end}`).join('')

describe('reading an answer stream', () => {
  it.each([
    ['LF', '\n'],
    ['CRLF', '\r\n'],
  ])('gives the same events with %s, however the bytes are split', async (_, end) => {
    for (const size of [1, 2, 3, 7, 1000]) expect(await read(write(end), size)).toEqual(EVENTS)
  })

  it('joins several data lines, and ignores comments and other fields', async () => {
    expect(await read(': keep-alive\n\nid: 4\nevent: x\ndata: a\ndata:b\n\n')).toEqual([
      { name: 'x', data: 'a\nb' },
    ])
  })

  it('does not deliver an event that was cut off', async () => {
    expect(await read('event: reading\ndata: {}\n\nevent: done\ndata: {"id"')).toEqual([
      { name: 'reading', data: '{}' },
    ])
  })

  it('gives up when nothing arrives for too long', async () => {
    const silent = new ReadableStream<Uint8Array>()
    await expect(readEvents(silent, 5).next()).rejects.toBeInstanceOf(StreamStalled)
  })
})
