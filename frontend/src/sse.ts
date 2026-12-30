export interface StreamEvent {
  name: string
  data: string
}

/** Nothing arrived for so long that the connection is probably dead. */
export class StreamStalled extends Error {}

const STALL_MS = 90_000

/**
 * Reads server-sent events from a response body. Copes with events, line endings and
 * multi-byte characters that are split between chunks.
 */
export async function* readEvents(
  body: ReadableStream<Uint8Array>,
  stallMs = STALL_MS,
): AsyncGenerator<StreamEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let name = 'message'
  let data: string[] = []
  try {
    for (;;) {
      const { done, value } = await readOrStall(reader, stallMs)
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true })
      for (;;) {
        const line = nextLine(buffer)
        if (!line) break
        buffer = buffer.slice(line.length)
        if (line.text === '') {
          if (data.length > 0) yield { name, data: data.join('\n') }
          name = 'message'
          data = []
          continue
        }
        const colon = line.text.indexOf(':')
        const field = colon < 0 ? line.text : line.text.slice(0, colon)
        const content = colon < 0 ? '' : line.text.slice(colon + 1).replace(/^ /, '')
        if (field === 'event') name = content
        if (field === 'data') data.push(content)
      }
      // An event without its closing blank line was cut off, so it isn't delivered.
      if (done) return
    }
  } finally {
    await reader.cancel().catch(() => undefined)
  }
}

/** The first complete line, or null. A final \r waits: a \n may start the next chunk. */
function nextLine(buffer: string): { text: string; length: number } | null {
  const end = buffer.search(/\r\n|\n|\r(?!$)/)
  if (end < 0) return null
  return { text: buffer.slice(0, end), length: end + (buffer.startsWith('\r\n', end) ? 2 : 1) }
}

async function readOrStall(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  stallMs: number,
): Promise<ReadableStreamReadResult<Uint8Array>> {
  let timer: ReturnType<typeof setTimeout> | undefined
  const stalled = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      reject(new StreamStalled())
    }, stallMs)
  })
  try {
    return await Promise.race([reader.read(), stalled])
  } finally {
    clearTimeout(timer)
  }
}
