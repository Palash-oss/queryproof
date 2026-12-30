import { useState, type SyntheticEvent } from 'react'
import {
  asProblem,
  type ColumnType,
  type Dataset,
  type Definition,
  type Operator,
  type Problem,
} from '../api'
import { usePage } from '../router'
import { useWorkspace } from '../workspace'
import { NeedsDataset } from './NeedsDataset'

export function Definitions() {
  usePage('Definitions')
  const { dataset } = useWorkspace()
  return (
    <div className="page">
      <h1 tabIndex={-1}>Definitions</h1>
      <p className="sub">
        Say once what a word like “sales” means. Queries that add up or average that column are
        checked against it, and the AI is told about it.
      </p>
      <NeedsDataset>{dataset && <Editor key={dataset.id} dataset={dataset} />}</NeedsDataset>
    </div>
  )
}

function Editor({ dataset }: { dataset: Dataset }) {
  const { setDefinitions, noteProblem } = useWorkspace()
  const [saving, setSaving] = useState(false)
  const [problem, setProblem] = useState<Problem | null>(null)
  const { definitions } = dataset

  async function save(next: Definition[]): Promise<boolean> {
    setSaving(true)
    setProblem(null)
    try {
      await setDefinitions(next)
      return true
    } catch (error) {
      const failed = asProblem(error)
      setProblem(failed)
      noteProblem(failed)
      return false
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <div className="paper tight" role="region" aria-label="Definitions" tabIndex={0}>
        <table className="grid plain">
          <thead>
            <tr>
              <th scope="col">Word</th>
              <th scope="col">Adds up</th>
              <th scope="col">Only rows where</th>
              <th scope="col">On</th>
              <th scope="col">
                <span className="hidden">Delete</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {definitions.length === 0 && (
              <tr>
                <td colSpan={5}>No definitions yet. Add one below.</td>
              </tr>
            )}
            {definitions.map((d) => (
              <tr key={d.id}>
                <td title={d.word}>{d.word}</td>
                <td>
                  {d.table}.{d.column}
                </td>
                <td>
                  {d.rule.column} {OPERATOR_WORDS[d.rule.op]}{' '}
                  {typeof d.rule.value === 'string' ? `“${d.rule.value}”` : d.rule.value}
                </td>
                <td>
                  <input
                    type="checkbox"
                    aria-label={`Use ${d.word}`}
                    checked={d.on}
                    disabled={saving}
                    onChange={(event) => {
                      const on = event.target.checked
                      void save(definitions.map((x) => (x.id === d.id ? { ...x, on } : x)))
                    }}
                  />
                </td>
                <td>
                  <button
                    type="button"
                    className="link"
                    disabled={saving}
                    onClick={() => {
                      void save(definitions.filter((x) => x.id !== d.id))
                    }}
                  >
                    Delete <span className="hidden">{d.word}</span>
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {problem && (
        <div className="note error" role="alert">
          <p>
            {problem.message} {problem.fix}
          </p>
        </div>
      )}
      <AddForm
        dataset={dataset}
        saving={saving}
        onAdd={(definition) => save([...definitions, definition])}
      />
    </>
  )
}

const OPERATOR_WORDS: Record<Operator, string> = {
  '=': 'is',
  '<>': 'is not',
  '>': 'is more than',
  '>=': 'is at least',
  '<': 'is less than',
  '<=': 'is at most',
}
const ANY_ORDER: Operator[] = ['=', '<>', '>', '>=', '<', '<=']
const OPERATORS: Record<ColumnType, Operator[]> = {
  text: ['=', '<>'],
  yes_no: ['=', '<>'],
  number: ANY_ORDER,
  date: ANY_ORDER,
}

interface AddProps {
  dataset: Dataset
  saving: boolean
  onAdd: (definition: Definition) => Promise<boolean>
}

function AddForm({ dataset, saving, onAdd }: AddProps) {
  const measures = dataset.tables.flatMap((t) =>
    t.columns
      .filter((c) => c.type === 'number' && !/(^|_)id$/i.test(c.name))
      .map((c) => ({ table: t, column: c.name, key: `${t.name}.${c.name}` })),
  )
  const [word, setWord] = useState('')
  const [measureKey, setMeasureKey] = useState('')
  const [ruleColumn, setRuleColumn] = useState('')
  const [chosenOp, setOp] = useState<Operator>('=')
  const [value, setValue] = useState('')
  const [problem, setProblem] = useState('')

  const measure = measures.find((m) => m.key === measureKey) ?? measures[0]
  const column = measure?.table.columns.find((c) => c.name === ruleColumn) ?? measure?.table.columns[0]
  if (!measure || !column) {
    return <p className="hint">Definitions need a number column, and this data has none.</p>
  }
  const operators = OPERATORS[column.type]
  const op = operators.includes(chosenOp) ? chosenOp : '='

  async function submit(event: SyntheticEvent) {
    event.preventDefault()
    if (!measure || !column) return
    const typed = column.type === 'yes_no' && value === '' ? 'true' : value.trim()
    if (word.trim() === '' || typed === '') {
      setProblem(word.trim() === '' ? 'Write the word you want to define.' : 'Write a value.')
      return
    }
    if (dataset.definitions.some((d) => d.word.toLowerCase() === word.trim().toLowerCase())) {
      setProblem(`“${word.trim()}” already has a definition. Delete it first to change it.`)
      return
    }
    if (column.type === 'number' && !Number.isFinite(Number(typed))) {
      setProblem(`${column.name} holds numbers, so the value must be a number.`)
      return
    }
    setProblem('')
    const saved = await onAdd({
      id: newId(),
      on: true,
      word: word.trim(),
      table: measure.table.name,
      column: measure.column,
      rule: { column: column.name, op, value: column.type === 'number' ? Number(typed) : typed },
    })
    if (saved) {
      setWord('')
      setValue('')
    }
  }

  return (
    <form
      className="form"
      noValidate
      aria-label="Add a definition"
      onSubmit={(event) => {
        void submit(event)
      }}
    >
      <label>
        Word
        <input
          className="field"
          placeholder="refunds"
          maxLength={40}
          value={word}
          onChange={(event) => {
            setWord(event.target.value)
          }}
        />
      </label>
      <label>
        Adds up
        <select
          className="field"
          value={measure.key}
          onChange={(event) => {
            setMeasureKey(event.target.value)
          }}
        >
          {measures.map((m) => (
            <option key={m.key}>{m.key}</option>
          ))}
        </select>
      </label>
      <label>
        Only rows where
        <select
          className="field"
          value={column.name}
          onChange={(event) => {
            setRuleColumn(event.target.value)
            setValue('')
          }}
        >
          {measure.table.columns.map((c) => (
            <option key={c.name}>{c.name}</option>
          ))}
        </select>
      </label>
      <label>
        Compare
        <select
          className="field"
          value={op}
          onChange={(event) => {
            setOp(event.target.value as Operator)
          }}
        >
          {operators.map((o) => (
            <option key={o} value={o}>
              {OPERATOR_WORDS[o]}
            </option>
          ))}
        </select>
      </label>
      <label>
        Value
        {column.type === 'yes_no' ? (
          <select
            className="field"
            value={value === '' ? 'true' : value}
            onChange={(event) => {
              setValue(event.target.value)
            }}
          >
            <option value="true">yes</option>
            <option value="false">no</option>
          </select>
        ) : (
          <input
            className="field"
            type={column.type === 'date' ? 'date' : 'text'}
            inputMode={column.type === 'number' ? 'decimal' : undefined}
            maxLength={200}
            value={value}
            onChange={(event) => {
              setValue(event.target.value)
            }}
          />
        )}
      </label>
      <button className="button" disabled={saving}>
        Add
      </button>
      {problem !== '' && (
        <p className="field-problem" role="alert">
          {problem}
        </p>
      )}
    </form>
  )
}

/** `crypto.randomUUID` only exists on secure pages, and this doesn't need to be secret. */
function newId(): string {
  return `d${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`
}
