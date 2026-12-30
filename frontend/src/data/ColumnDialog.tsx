import { getColumn } from '../api'
import { Dialog } from '../Dialog'
import { Failure } from '../Failure'
import { formatCell, formatNumber, TYPE_WORDS } from '../format'
import { useDatasetLoad } from '../workspace'

interface Props {
  table: string
  column: string
  onClose: () => void
  onInsert?: () => void
}

/** What is inside one column: its blanks, range and most common values. */
export function ColumnDialog({ table, column, onClose, onInsert }: Props) {
  const loaded = useDatasetLoad(JSON.stringify(['column', table, column]), (id, signal) =>
    getColumn(id, table, column, signal),
  )
  return (
    <Dialog title={`${table}.${column}`} onClose={onClose}>
      {loaded.state === 'loading' && <p role="status">Reading the column…</p>}
      {loaded.state === 'failed' && <Failure problem={loaded.problem} onRetry={loaded.retry} />}
      {loaded.state === 'ready' && (
        <dl className="profile">
          <dt>Holds</dt>
          <dd>{TYPE_WORDS[loaded.value.type]}</dd>
          <dt>Rows</dt>
          <dd>{formatNumber(loaded.value.row_count)}</dd>
          <dt>Blank</dt>
          <dd>{formatNumber(loaded.value.blanks)}</dd>
          <dt>Different values</dt>
          <dd>{formatNumber(loaded.value.distinct)}</dd>
          <dt>Lowest</dt>
          <dd>{formatCell(loaded.value.lowest, column)}</dd>
          <dt>Highest</dt>
          <dd>{formatCell(loaded.value.highest, column)}</dd>
          <dt>Most common</dt>
          <dd>
            {loaded.value.common.length === 0
              ? 'none'
              : loaded.value.common
                  .map((c) => `${formatCell(c.value, column)} (${formatNumber(c.count)})`)
                  .join(', ')}
          </dd>
        </dl>
      )}
      <div className="dialog-buttons">
        {onInsert && (
          <button type="button" className="button quiet" onClick={onInsert}>
            Insert into query
          </button>
        )}
        <button type="button" className="button quiet" onClick={onClose}>
          Close
        </button>
      </div>
    </Dialog>
  )
}
