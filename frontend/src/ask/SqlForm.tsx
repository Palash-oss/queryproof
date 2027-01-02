import { lazy, Suspense, useId, useState } from 'react'
import { ColumnDialog } from '../data/ColumnDialog'
import { formatNumber } from '../format'
import { TypeMark } from '../TypeMark'
import { useAsking, useData } from '../workspace'
import { useCheckSql } from './usePaperActions'

// The editor is the heaviest part of the app, so it loads only when it's needed.
const SqlEditor = lazy(() => import('./SqlEditor'))

/** Check a query that came from somewhere else. */
export function SqlForm() {
  const { dataset } = useData()
  const { sql, setSql } = useAsking()
  const check = useCheckSql()
  const hintId = useId()
  const [isEmpty, setIsEmpty] = useState(false)
  const [column, setColumn] = useState<{ table: string; column: string } | null>(null)
  if (!dataset) return null

  function run() {
    if (!dataset) return
    setIsEmpty(sql.trim() === '')
    if (sql.trim() !== '') check(sql, dataset.id)
  }

  return (
    <div className="rail">
      <div className="editor-box">
        <Suspense fallback={<p className="hint">Opening the editor…</p>}>
          <SqlEditor
            value={sql}
            onChange={setSql}
            onRun={run}
            tables={dataset.tables}
            describedBy={hintId}
          />
        </Suspense>
      </div>
      <button type="button" className="button full" onClick={run}>
        Check this query
      </button>
      <p className="hint" id={hintId}>
        Or press Ctrl and Enter (Cmd and Enter on a Mac). To leave the editor with the keyboard, press
        Escape, then Tab.
      </p>
      {isEmpty && sql.trim() === '' && (
        <div className="note" role="alert">
          <p>Paste or write a query first.</p>
        </div>
      )}
      <h2 className="rail-title">Tables you can use</h2>
      <div className="tables">
        {dataset.tables.map((table, i) => (
          <details key={table.name} open={dataset.tables.length === 1 || i === 1}>
            <summary>
              {table.name}
              <span>
                {formatNumber(table.row_count)} <span className="hidden">rows</span>
              </span>
            </summary>
            {table.columns.map((c) => (
              <button
                key={c.name}
                type="button"
                onClick={() => {
                  setColumn({ table: table.name, column: c.name })
                }}
              >
                {c.name}
                <TypeMark type={c.type} />
              </button>
            ))}
          </details>
        ))}
      </div>
      {column && (
        <ColumnDialog
          {...column}
          onClose={() => {
            setColumn(null)
          }}
          onInsert={() => {
            const name = quoteName(column.column)
            setSql(
              sql.trim() === ''
                ? `SELECT ${name}\nFROM ${quoteName(column.table)}\nLIMIT 100`
                : `${sql} ${name}`,
            )
            setColumn(null)
          }}
        />
      )}
    </div>
  )
}

const quoteName = (name: string) =>
  /^[a-z_][a-z0-9_]*$/i.test(name) ? name : `"${name.replaceAll('"', '""')}"`
