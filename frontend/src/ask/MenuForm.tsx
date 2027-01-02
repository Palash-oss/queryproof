import { useState, type SyntheticEvent } from 'react'
import { getMenus, type Measure, type MenuChoice, type MenuFilter, type MenuOperator } from '../api'
import { Failure } from '../Failure'
import { useAsking, useData, useDatasetLoad } from '../workspace'

const HOW_WORDS: Record<Measure['how'], string> = {
  total: 'total',
  average: 'average',
  count: 'number of rows',
}
const HOWS = ['total', 'average', 'count'] as const

const COMPARE: Record<MenuFilter['type'], [MenuOperator, string][]> = {
  text: [
    ['=', 'is'],
    ['<>', 'is not'],
  ],
  yes_no: [['=', 'is']],
  number: [
    ['=', 'is'],
    ['<>', 'is not'],
    ['>', 'is above'],
    ['<', 'is below'],
  ],
  date: [
    ['during', 'is in'],
    ['=', 'is'],
    ['>=', 'is on or after'],
    ['<=', 'is on or before'],
  ],
}

const LIMITS = [
  { key: 'top 3', words: 'only the highest 3', top: 3, highest: true },
  { key: 'top 5', words: 'only the highest 5', top: 5, highest: true },
  { key: 'top 10', words: 'only the highest 10', top: 10, highest: true },
  { key: 'low 5', words: 'only the lowest 5', top: 5, highest: false },
]

const keyOf = (item: { table: string; column: string | null }) =>
  JSON.stringify([item.table, item.column])

/** Builds a question from menus, for people who don't write SQL. */
export function MenuForm() {
  const menus = useDatasetLoad('menus', getMenus)
  if (menus.state === 'loading') return <p className="hint">Reading your columns…</p>
  if (menus.state === 'failed') return <Failure problem={menus.problem} onRetry={menus.retry} />
  if (menus.value.measures.length === 0) {
    return <p className="hint">There is nothing to count or add up in this data yet.</p>
  }
  return <Menus measures={menus.value.measures} />
}

function Menus({ measures }: { measures: Measure[] }) {
  const { dataset } = useData()
  const { main } = useAsking()
  const hows = HOWS.filter((h) => measures.some((m) => m.how === h))
  const [chosenHow, setHow] = useState<Measure['how']>('total')
  const [measureKey, setMeasureKey] = useState('')
  const [groupKey, setGroupKey] = useState('')
  const [filterKey, setFilterKey] = useState('')
  const [op, setOp] = useState<MenuOperator>('=')
  const [limitKey, setLimitKey] = useState('')
  const [value, setValue] = useState('')
  const [problem, setProblem] = useState('')

  // A choice that the menus above no longer offer falls back to the first one.
  const how = hows.includes(chosenHow) ? chosenHow : (hows[0] ?? 'count')
  const offered = measures.filter((m) => m.how === how)
  const likely = offered.find((m) => /total|amount|sales|revenue|value/i.test(m.column ?? ''))
  const measure = offered.find((m) => keyOf(m) === measureKey) ?? likely ?? offered[0]
  const group = measure?.groups.find((g) => keyOf(g) === groupKey)
  const filter = measure?.filters.find((f) => keyOf(f) === filterKey)
  const compare = filter ? COMPARE[filter.type] : []
  const chosenOp = compare.some(([o]) => o === op) ? op : (compare[0]?.[0] ?? '=')
  const limit = group && LIMITS.find((l) => l.key === limitKey)

  function submit(event: SyntheticEvent) {
    event.preventDefault()
    if (!measure || !dataset) return
    const typed = value.trim()
    if (filter && typed === '') {
      setProblem(`Choose a value for ${filter.words}.`)
      return
    }
    if (filter?.type === 'number' && !Number.isFinite(Number(typed))) {
      setProblem(`${capital(filter.words)} holds numbers, so the value must be a number.`)
      return
    }
    if (chosenOp === 'during' && !/^\d{4}(-(0[1-9]|1[0-2]))?$/.test(typed)) {
      setProblem('Write a month such as 2026-02, or a year such as 2026.')
      return
    }
    setProblem('')
    const choice: MenuChoice = {
      how,
      table: measure.table,
      column: measure.column,
      group: group ? { table: group.table, column: group.column } : null,
      filter: filter
        ? {
            table: filter.table,
            column: filter.column,
            op: chosenOp,
            value: filter.type === 'number' ? Number(typed) : typed,
          }
        : null,
      ...(limit && { top: limit.top, highest: limit.highest }),
    }
    const words = [
      how === 'count' ? 'Number of' : how === 'total' ? 'Total' : 'Average',
      measure.words,
      group ? `for each ${group.words}` : '',
      limit ? `, ${limit.words}` : '',
      filter
        ? `where ${filter.words} ${compare.find(([o]) => o === chosenOp)?.[1] ?? ''} ${typed}`
        : '',
    ]
    main.start({ dataset_id: dataset.id, build: choice }, words.filter(Boolean).join(' ').replace(' ,', ','))
  }

  return (
    <form className="menus" onSubmit={submit} noValidate>
      <label>
        Show me the
        <select
          className="field"
          value={how}
          onChange={(event) => {
            setHow(event.target.value as Measure['how'])
          }}
        >
          {hows.map((h) => (
            <option key={h} value={h}>
              {HOW_WORDS[h]}
            </option>
          ))}
        </select>
      </label>
      <label>
        {how === 'count' ? 'in' : 'of'}
        <select
          className="field"
          value={measure ? keyOf(measure) : ''}
          onChange={(event) => {
            setMeasureKey(event.target.value)
          }}
        >
          {offered.map((m) => (
            <option key={keyOf(m)} value={keyOf(m)}>
              {m.words}
            </option>
          ))}
        </select>
      </label>
      <label>
        for each
        <select
          className="field"
          value={group ? keyOf(group) : ''}
          onChange={(event) => {
            setGroupKey(event.target.value)
          }}
        >
          <option value="">everything together</option>
          {measure?.groups.map((g) => (
            <option key={keyOf(g)} value={keyOf(g)}>
              {g.words}
            </option>
          ))}
        </select>
      </label>
      {group && (
        <label>
          showing
          <select
            className="field"
            value={limit?.key ?? ''}
            onChange={(event) => {
              setLimitKey(event.target.value)
            }}
          >
            <option value="">all of them</option>
            {LIMITS.map((l) => (
              <option key={l.key} value={l.key}>
                {l.words}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        only where
        <select
          className="field"
          value={filter ? keyOf(filter) : ''}
          onChange={(event) => {
            setFilterKey(event.target.value)
            setValue('')
            setProblem('')
          }}
        >
          <option value="">all rows</option>
          {measure?.filters.map((f) => (
            <option key={keyOf(f)} value={keyOf(f)}>
              {f.words}
            </option>
          ))}
        </select>
      </label>
      {filter && (
        <div className="two">
          <select
            className="field"
            aria-label="How to compare"
            value={chosenOp}
            onChange={(event) => {
              setOp(event.target.value as MenuOperator)
              // A month and a day are written differently.
              if (filter.type === 'date') setValue('')
            }}
          >
            {compare.map(([o, words]) => (
              <option key={o} value={o}>
                {words}
              </option>
            ))}
          </select>
          <input
            className="field"
            aria-label="Value"
            aria-invalid={problem !== ''}
            type={chosenOp === 'during' ? 'month' : filter.type === 'date' ? 'date' : 'text'}
            placeholder={chosenOp === 'during' ? '2026-02' : undefined}
            inputMode={filter.type === 'number' ? 'decimal' : undefined}
            list="menu-values"
            autoComplete="off"
            value={value}
            onChange={(event) => {
              setValue(event.target.value)
            }}
          />
          {filter.values.length > 0 && filter.type !== 'date' && (
            <datalist id="menu-values">
              {filter.values.map((v) => (
                <option key={v} value={v} />
              ))}
            </datalist>
          )}
        </div>
      )}
      <button className="button full">Get the answer</button>
      {problem !== '' && (
        <div className="note error" role="alert">
          <p>{problem}</p>
        </div>
      )}
    </form>
  )
}

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)
