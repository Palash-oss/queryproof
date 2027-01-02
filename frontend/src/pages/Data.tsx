import { useState, type ReactNode } from 'react'
import { getPreview, type Dataset, type Table } from '../api'
import { AddFilesButton, PasteButton } from '../data/AddData'
import { ColumnDialog } from '../data/ColumnDialog'
import { FileCheck } from '../data/FileCheck'
import { Failure } from '../Failure'
import { count, formatTime } from '../format'
import { DataTable } from '../paper/DataTable'
import { usePage } from '../router'
import { TypeMark } from '../TypeMark'
import { SAMPLE_ID, useDatasetLoad, useData } from '../workspace'
import { NeedsDataset } from './NeedsDataset'

export function Data() {
  usePage('Data')
  const { datasets, dataset, select, deleteCurrent, busy } = useData()
  const isSample = dataset === null || dataset.id === SAMPLE_ID
  const others =
    datasets.state === 'ready' ? datasets.value.filter((d) => d.id !== dataset?.id) : []

  return (
    <div className="page">
      <div className="page-title">
        <div>
          <h1 tabIndex={-1}>Data</h1>
          <p className="sub">
            {isSample
              ? 'You are looking at the sample shop, an invented home-goods business. Add your own files to use them instead.'
              : 'Choose a column to look inside it. Add more files to use them together.'}
          </p>
        </div>
        <AddBox isSample={isSample}>
          {others.map((d) => (
            <button
              key={d.id}
              type="button"
              className="link"
              disabled={busy !== null}
              onClick={() => {
                select(d.id)
              }}
            >
              {d.id === SAMPLE_ID ? 'Back to the sample shop' : `Open ${d.name}`}
            </button>
          ))}
        </AddBox>
      </div>
      <NeedsDataset>
        {dataset && (
          <>
            {dataset.delete_at !== null && (
              <div className="note manila">
                <p>
                  Your files are deleted on <strong>{formatTime(dataset.delete_at)}</strong>, with
                  every answer about them.
                </p>
                <button
                  type="button"
                  className="link"
                  disabled={busy !== null}
                  onClick={deleteCurrent}
                >
                  Delete now
                </button>
              </div>
            )}
            <FileCheck dataset={dataset} />
            <Links links={dataset.links} />
            <Tables key={dataset.id} tables={dataset.tables} />
          </>
        )}
      </NeedsDataset>
    </div>
  )
}

/** Where files go in: dropped, picked or pasted. */
function AddBox({ isSample, children }: { isSample: boolean; children: ReactNode }) {
  const { busy } = useData()
  const [isOver, setIsOver] = useState(false)
  return (
    <section
      className={isOver ? 'add-box over' : 'add-box'}
      aria-labelledby="add-box"
      aria-busy={busy !== null}
      onDragOver={() => {
        setIsOver(true)
      }}
      onDragLeave={() => {
        setIsOver(false)
      }}
      onDrop={() => {
        // The page itself takes the files, wherever they land.
        setIsOver(false)
      }}
    >
      <h2 id="add-box">
        {busy !== null ? `${busy}…` : isSample ? 'Drop your CSV files here' : 'Drop more files here'}
      </h2>
      <p>CSV, up to 20 MB each. They are deleted after 24 hours.</p>
      <div className="buttons">
        <AddFilesButton words="Add CSV" />
        <PasteButton words="Paste a table" />
        {children}
      </div>
    </section>
  )
}

function Links({ links }: { links: Dataset['links'] }) {
  if (links.length === 0) return null
  return (
    <section className="links" aria-labelledby="links">
      <h2 id="links">How the tables connect</h2>
      <ul>
        {links.map((l) => (
          <li key={`${l.table}.${l.column} ${l.to_table}.${l.to_column}`}>
            <code>
              {l.table}.{l.column}
            </code>{' '}
            points to{' '}
            <code>
              {l.to_table}.{l.to_column}
            </code>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** One table at a time, so that the page stays short however many there are. */
function Tables({ tables }: { tables: Table[] }) {
  const [name, setName] = useState('')
  const table = tables.find((t) => t.name === name) ?? tables[0]
  if (!table) return null
  return (
    <>
      {tables.length > 1 && (
        <div className="modes table-tabs" role="group" aria-label="Table to look at">
          {tables.map((t) => (
            <button
              key={t.name}
              type="button"
              aria-pressed={t === table}
              onClick={() => {
                setName(t.name)
              }}
            >
              {t.name}
            </button>
          ))}
        </div>
      )}
      <TablePreview key={table.name} table={table} />
    </>
  )
}

function TablePreview({ table }: { table: Table }) {
  const preview = useDatasetLoad(JSON.stringify(['preview', table.name]), (id, signal) =>
    getPreview(id, table.name, signal),
  )
  const [column, setColumn] = useState<string | null>(null)
  return (
    <section className="paper table-paper">
      <h2>
        {table.name} <span>{count(table.row_count, 'row')}</span>
      </h2>
      <div className="columns">
        {table.columns.map((c) => (
          <button
            key={c.name}
            type="button"
            onClick={() => {
              setColumn(c.name)
            }}
          >
            {c.name} <TypeMark type={c.type} short />
          </button>
        ))}
      </div>
      {preview.state === 'loading' && (
        <p className="slip empty" role="status">
          Getting the first rows…
        </p>
      )}
      {preview.state === 'failed' && <Failure problem={preview.problem} onRetry={preview.retry} />}
      {preview.state === 'ready' && (
        <div className="preview">
          <DataTable
            result={preview.value}
            label={`First rows of ${table.name}`}
            sortable={false}
          />
          {table.row_count > preview.value.rows.length && (
            <p className="meta">Showing the first {count(preview.value.rows.length, 'row')}.</p>
          )}
        </div>
      )}
      {column !== null && (
        <ColumnDialog
          table={table.name}
          column={column}
          onClose={() => {
            setColumn(null)
          }}
        />
      )}
    </section>
  )
}
