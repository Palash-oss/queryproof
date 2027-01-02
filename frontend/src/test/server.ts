/** A pretend server for tests: it answers in the shapes of docs/CONTRACT.md. */
import { vi } from 'vitest'
import type {
  Answer,
  Check,
  ColumnType,
  Dataset,
  Definition,
  Inspection,
  Result,
  Table,
} from '../api'

export const table = (name: string, columns: Record<string, ColumnType>, rows = 3): Table => ({
  name,
  row_count: rows,
  columns: Object.entries(columns).map(([column, type]) => ({ name: column, type })),
})

export const result = (columns: Record<string, ColumnType>, rows: Result['rows']): Result => ({
  columns: Object.entries(columns).map(([name, type]) => ({ name, type })),
  rows,
  truncated: false,
})

const sales: Definition = {
  id: 'sales',
  on: true,
  word: 'sales',
  table: 'orders',
  column: 'total',
  rule: { column: 'status', op: '<>', value: 'cancelled' },
}

export const sampleShop: Dataset = {
  id: 'sample',
  name: 'Sample shop',
  currency: 'INR',
  tables: [
    table('customers', { id: 'number', name: 'text', city: 'text' }),
    table('orders', { id: 'number', status: 'text', total: 'number' }),
  ],
  links: [],
  definitions: [sales],
  delete_at: null,
  notes: [],
}

export const myFiles: Dataset = {
  ...sampleShop,
  id: 'mine',
  name: 'my_orders',
  currency: null,
  tables: [table('my_orders', { order_id: 'number', city: 'text', amount: 'number' })],
  definitions: [],
  delete_at: '2099-01-02T03:04:00Z',
  notes: ['order_date was read as day/month/year.'],
}

const check = (id: string, name: string, more: Partial<Check> = {}): Check => ({
  id,
  name,
  state: 'fine',
  finding: 'Nothing wrong here.',
  counts: {},
  has_evidence: false,
  ...more,
})

const right: Inspection = {
  sql: 'SELECT SUM(o.total) AS sales\nFROM orders o',
  checks: [check('only_reads', 'Only reads data'), check('counted_twice', 'Nothing counted twice')],
  result: result({ sales: 'number' }, [[832054]]),
  error: null,
  correction: null,
}

export const wrong: Inspection = {
  sql: 'SELECT SUM(o.total) AS sales\nFROM orders o\nJOIN order_items i ON i.order_id = o.id',
  checks: [
    check('only_reads', 'Only reads data', {
      finding: 'One SELECT statement. Nothing can be changed.',
    }),
    check('counted_twice', 'Nothing counted twice', {
      state: 'problem',
      finding:
        '218 orders became 437 rows after joining, so some orders were added more than once.',
      counts: { rows: 218, joined_rows: 437 },
      has_evidence: true,
    }),
    check('left_out', 'Nothing left out', {
      state: 'problem',
      finding: '7 orders have no match in the joined table, so they were silently dropped.',
      counts: { rows: 7 },
      has_evidence: true,
    }),
  ],
  result: result({ sales: 'number' }, [[1940358]]),
  error: null,
  correction: {
    explanation: 'order_items isn’t used anywhere, so the join was removed.',
    diff: [
      { kind: 'same', text: 'SELECT SUM(o.total) AS sales' },
      { kind: 'same', text: 'FROM orders o' },
      { kind: 'removed', text: 'JOIN order_items i ON i.order_id = o.id' },
    ],
    inspection: right,
  },
}

export const verified: Answer = {
  id: 'a1',
  dataset_id: 'sample',
  dataset_name: 'Sample shop',
  currency: 'INR',
  kind: 'question',
  question: 'What are our total sales?',
  written_by: 'prewritten',
  understood: null,
  outcome: 'answered',
  first: wrong,
  second: {
    sql: 'SELECT SUM(x) FROM (SELECT SUM(total) AS x FROM orders GROUP BY customer_id)',
    result: result({ x: 'number' }, [[832054]]),
    agrees: true,
  },
  label: 'verified',
  reason: 'The first query was wrong. This is the corrected number, and a second query agrees.',
  ask: null,
  choices: [],
  add: null,
  model: null,
  ms: 40,
  created_at: '2026-12-30T10:00:00Z',
}

export type Event = [name: string, data: unknown]

export const eventsFor = (answer: Answer): Event[] => [
  ['reading', { step: 'Writing the query' }],
  ...(answer.first
    ? ([
        ['query', { sql: answer.first.sql }],
        ['checks', { checks: answer.first.checks, result: answer.first.result }],
      ] as Event[])
    : []),
  ['done', answer],
]

export const eventText = ([name, data]: Event) =>
  `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`

/** A stream that the test feeds by hand. */
export function openStream() {
  const encoder = new TextEncoder()
  let controller: ReadableStreamDefaultController<Uint8Array> | undefined
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      controller = c
    },
  })
  return {
    response: new Response(body, { headers: { 'Content-Type': 'text/event-stream' } }),
    send: (event: Event) => controller?.enqueue(encoder.encode(eventText(event))),
    end: () => controller?.close(),
  }
}

export const streamOf = (events: Event[]) =>
  new Response(events.map(eventText).join(''), {
    headers: { 'Content-Type': 'text/event-stream' },
  })

export const problem = (status: number, code: string, message: string, fix = 'Try again.') =>
  Response.json({ code, message, fix }, { status })

export interface Call {
  path: string
  body: unknown
}
type Reply = (call: Call) => Response | Promise<Response>

const evidence = result({ times_counted: 'number', id: 'number', status: 'text' }, [
  [3, 1, 'delivered'],
  [2, 2, null],
])

/** Give a route as "GET /api/status" to replace what it says. Returns every call made. */
export function startServer(routes: Record<string, Reply> = {}) {
  const calls: Record<string, Call[]> = {}
  const all: Record<string, Reply> = {
    'GET /api/status': () => Response.json({ ai_available: true, build_commit: null, max_upload_bytes: 4_000_000 }),
    'GET /api/datasets': () => Response.json([sampleShop]),
    'GET /api/datasets/:id/questions': () =>
      Response.json([
        { question: 'What are our total sales?' },
        { question: 'Which city sold the most?' },
        { question: 'What was our profit?' },
      ]),
    'GET /api/datasets/:id/file-check': () => Response.json([]),
    'GET /api/datasets/:id/preview/:table': () => Response.json(evidence),
    'GET /api/datasets/:id/menus': () => Response.json({ measures: [] }),
    'GET /api/datasets/:id/ai-message': () => Response.json({ message: 'Write one query' }),
    'GET /api/answers': () => Response.json([]),
    'GET /api/answers/:id/evidence/:check': () => Response.json(evidence),
    'GET /api/answers/:id/breakdowns': () => Response.json([]),
    'GET /api/benchmark': () => problem(404, 'no_benchmark', 'No benchmark yet.'),
    'POST /api/answers': () => streamOf(eventsFor(verified)),
    ...routes,
  }
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>(async (input, init) => {
      const url = new URL(input as string, location.origin)
      const method = init?.method ?? 'GET'
      const found = Object.entries(all).find(([route]) => matches(route, method, url.pathname))
      if (!found) return problem(404, 'not_found', `No route for ${method} ${url.pathname}`)
      const { body } = init ?? {}
      const call = {
        path: url.pathname + url.search,
        body: typeof body === 'string' ? (JSON.parse(body) as unknown) : body,
      }
      ;(calls[found[0]] ??= []).push(call)
      const response = await found[1](call)
      init?.signal?.throwIfAborted()
      return response
    }),
  )
  return { calls: (route: string) => calls[route] ?? [] }
}

function matches(route: string, method: string, path: string): boolean {
  const [routeMethod, pattern = ''] = route.split(' ')
  if (routeMethod !== method) return false
  const parts = pattern.split('/')
  const given = path.split('/')
  return parts.length === given.length && parts.every((p, i) => p.startsWith(':') || p === given[i])
}
