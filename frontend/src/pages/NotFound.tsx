import { Link, useAddress, usePage } from '../router'

export function NotFound() {
  const { pathname } = useAddress()
  usePage('Page not found')
  return (
    <div className="page lost">
      <section className="sheet">
        <div className="pad">
          <p className="lost-address">
            <s>{decode(pathname)}</s>
          </p>
          <h1 tabIndex={-1}>There&apos;s nothing here</h1>
          <p className="sub">
            This address doesn&apos;t match any page. It may have been typed wrongly, or an old link
            may have changed.
          </p>
          <div className="buttons">
            <Link to="/ask" className="button">
              Ask a question
            </Link>
            <Link to="/" className="button quiet">
              Go to the home page
            </Link>
          </div>
        </div>
      </section>
    </div>
  )
}

export function decode(text: string): string {
  try {
    return decodeURIComponent(text)
  } catch {
    return text
  }
}
