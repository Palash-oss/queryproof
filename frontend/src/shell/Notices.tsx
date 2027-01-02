import { useAddress } from '../router'
import { useData, useNotices } from '../workspace'

/** News about the data: being read, added, deleted, or what went wrong. */
export function NoticeStrip() {
  const { busy } = useData()
  const { notice, dismissNotice } = useNotices()
  const { pathname } = useAddress()
  const shown = notice && (notice.path === undefined || notice.path === pathname) ? notice : null
  return (
    <>
      <div role="status">
        {busy !== null && (
          <div className="note busy">
            <p>{busy}…</p>
          </div>
        )}
        {shown && !shown.isError && (
          <div className="note">
            <p>{shown.text}</p>
            <button type="button" className="link" onClick={dismissNotice}>
              Dismiss
            </button>
          </div>
        )}
      </div>
      {shown?.isError && (
        <div className="note error" role="alert">
          <p>
            <strong>{shown.text}</strong> {shown.fix}
          </p>
          <button type="button" className="link" onClick={dismissNotice}>
            Dismiss
          </button>
        </div>
      )}
    </>
  )
}
