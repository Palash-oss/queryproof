import type { ReactNode } from 'react'
import { Failure } from '../Failure'
import { useData } from '../workspace'

/** Shows its children once there is a dataset to work with. */
export function NeedsDataset({ children }: { children: ReactNode }) {
  const { datasets, dataset } = useData()
  if (datasets.state === 'failed') {
    return <Failure problem={datasets.problem} onRetry={datasets.retry} />
  }
  if (!dataset) {
    return (
      <p className="hint" role="status">
        Opening your data…
      </p>
    )
  }
  return children
}
