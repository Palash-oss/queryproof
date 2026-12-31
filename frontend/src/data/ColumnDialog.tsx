import { getColumn, type ColumnProfile } from '../api'
import { Dialog } from '../Dialog'
import { Failure } from '../Failure'
import { count, formatCell, formatNumber } from '../format'
import { TypeMark } from '../TypeMark'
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
      {loaded.state === 'ready' && <Profile profile={loaded.value} />}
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

function Profile({ profile }: { profile: ColumnProfile }) {
  const { name, type, row_count, blanks, distinct, lowest, highest, common } = profile
  const filled = row_count - blanks
  const most = Math.max(...common.map((c) => c.count), 1)
  return (
    <>
      <dl className="profile">
        <dt>Holds</dt>
        <dd>
          <TypeMark type={type} />
        </dd>
        <dt>Blank</dt>
        <dd>
          <Share part={blanks} whole={row_count} isBad />
          {blanks === 0 ? 'none' : formatNumber(blanks)} of {count(row_count, 'row')}
        </dd>
        <dt>Different values</dt>
        <dd>
          <Share part={distinct} whole={filled} />
          {formatNumber(distinct)}
          {filled > 0 && distinct === filled && ', so every one is different'}
        </dd>
        <dt>Range</dt>
        <dd>
          {lowest === null
            ? 'nothing to compare'
            : `${formatCell(lowest, name)} to ${formatCell(highest, name)}`}
        </dd>
      </dl>
      <h3>Most common</h3>
      {common.length === 0 ? (
        <p className="meta">There are no values in this column.</p>
      ) : (
        <ul className="common">
          {common.map((c, i) => (
            <li key={i}>
              <span title={formatCell(c.value, name)}>{formatCell(c.value, name)}</span>
              <Share part={c.count} whole={most} />
              <span>{formatNumber(c.count)}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

/** A small bar. The number is always written beside it. */
function Share({ part, whole, isBad = false }: { part: number; whole: number; isBad?: boolean }) {
  const percent = whole > 0 ? Math.min(100, (part / whole) * 100) : 0
  return (
    <span className={isBad ? 'share bad' : 'share'} aria-hidden="true">
      <span style={{ width: `${String(percent)}%` }} />
    </span>
  )
}
