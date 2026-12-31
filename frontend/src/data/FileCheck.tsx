import { useCallback } from 'react'
import { getFileCheck, getFileCheckEvidence, type Dataset, type FileFinding } from '../api'
import { Failure } from '../Failure'
import { formatNumber } from '../format'
import { CheckLine } from '../paper/CheckLine'
import { useEvidence } from '../paper/useEvidence'
import { useDatasetLoad } from '../workspace'

const NAMES: Record<FileFinding['kind'], string> = {
  repeated_rows: 'Repeated rows',
  repeated_id: 'Repeated id',
  blanks: 'Blanks',
  mixed_spelling: 'Mixed spelling',
  text_among_numbers: 'Text among numbers',
  unusual_values: 'Unusual values',
  future_dates: 'Future dates',
  no_match: 'No match',
}

/** What in these files could make a number wrong, before anyone asks a question. */
export function FileCheck({ dataset }: { dataset: Dataset }) {
  const check = useDatasetLoad('file-check', getFileCheck)
  if (check.state === 'failed') return <Failure problem={check.problem} onRetry={check.retry} />
  const findings = check.state === 'ready' ? check.value : null
  return (
    <section className="sheet file-check" aria-labelledby="file-check">
      <div className="pad">
        <h2 id="file-check">File check</h2>
        <p className="asked" role="status">
          {findings === null
            ? 'Looking for blanks, repeats and mixed spellings…'
            : findings.length === 0
              ? 'No blanks, repeats, mixed spellings or missing matches found.'
              : `${String(findings.length)} thing${findings.length === 1 ? '' : 's'} that could make a number wrong.`}
        </p>
      </div>
      <dl className="particulars health">
        <div>
          <dt>Tables</dt>
          <dd>{formatNumber(dataset.tables.length)}</dd>
        </div>
        <div>
          <dt>Rows</dt>
          <dd>{formatNumber(dataset.tables.reduce((sum, t) => sum + t.row_count, 0))}</dd>
        </div>
        <div>
          <dt>Columns</dt>
          <dd>{formatNumber(dataset.tables.reduce((sum, t) => sum + t.columns.length, 0))}</dd>
        </div>
        <div>
          <dt>To look at</dt>
          <dd className={findings?.length === 0 ? 'is-green' : findings ? 'is-red' : undefined}>
            {findings === null ? '…' : formatNumber(findings.length)}
          </dd>
        </div>
      </dl>
      {findings === null && <div className="checking" />}
      {findings && findings.length > 0 && (
        <Findings
          key={JSON.stringify([dataset.id, dataset.tables])}
          datasetId={dataset.id}
          findings={findings}
        />
      )}
    </section>
  )
}

function Findings({ datasetId, findings }: { datasetId: string; findings: FileFinding[] }) {
  const fetchPage = useCallback(
    (index: string, offset: number, limit: number) =>
      getFileCheckEvidence(datasetId, Number(index), offset, limit),
    [datasetId],
  )
  const evidence = useEvidence(fetchPage)
  return (
    <ul className="lines">
      {findings.map((finding, i) => (
        <CheckLine
          key={i}
          id={String(i)}
          state="problem"
          name={NAMES[finding.kind] + (finding.column === null ? '' : ` in ${finding.column}`)}
          detail={finding.table}
          finding={finding.finding}
          counts={finding.counts}
          evidence={evidence}
        />
      ))}
    </ul>
  )
}
