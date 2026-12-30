import { useState } from 'react'
import { getPreview, type Table } from '../api'
import { AddFilesButton, PasteButton } from '../data/AddData'
import { ColumnDialog } from '../data/ColumnDialog'
import { FileCheck } from '../data/FileCheck'
import { Failure } from '../Failure'
import { count, formatTime } from '../format'
import { DataTable } from '../paper/DataTable'
import { usePage } from '../router'
import { SAMPLE_ID, useDatasetLoad, useWorkspace } from '../workspace'
import { NeedsDataset } from './NeedsDataset'

export function Data() {
  usePage('Data')
  const { datasets, dataset, select, deleteCurrent, busy } = useWorkspace()
  const isSample = dataset?.id === SAMPLE_ID
  const others =
    datasets.state === 'ready' ? datasets.value.filter((d) => d.id !== dataset?.id) : []

  return (
    <div className="page">
      <div className="page-title">
        <h1 tabIndex={-1}>Data</h1>
        <AddFilesButton words="Add CSV" />
        <PasteButton words="Paste a table" />
        {others.map((d) => (
          <button
            key={d.id}
            type="button"
            className="button quiet"
            disabled={busy !== null}
            onClick={() => {
              select(d.id)
            }}
          >
            {d.id === SAMPLE_ID ? 'Back to the sample shop' : `Open ${d.name}`}
          </button>
        ))}
      </div>
      <p className="sub">
        {isSample
          ? 'An invented home-goods shop. Add your own files to replace it, or drop them anywhere on the page.'
          : 'Choose a column to look inside it. Add more files to use them together, or drop them anywhere on the page.'}
      </p>
      <NeedsDataset>
        {dataset && (
          <>
            {dataset.delete_at !== null && (
              <div className="note">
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
            {dataset.tables.map((table) => (
              <TablePreview key={`${dataset.id} ${table.name}`} table={table} />
            ))}
          </>
        )}
      </NeedsDataset>
    </div>
  )
}

function TablePreview({ table }: { table: Table }) {
  const preview = useDatasetLoad(JSON.stringify(['preview', table.name]), (id, signal) =>
    getPreview(id, table.name, signal),
  )
  const [column, setColumn] = useState<string | null>(null)
  return (
    <section className="paper">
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
            {c.name}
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
