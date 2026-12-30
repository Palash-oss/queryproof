import { Link, usePage } from '../router'

export function Privacy() {
  usePage('Privacy')
  return (
    <div className="page prose">
      <h1 tabIndex={-1}>Privacy</h1>
      <p className="sub">What is stored, what the AI sees, and when your files are deleted.</p>
      <section className="paper">
        <h2>What is stored</h2>
        <ul>
          <li>The files you add, on our server, so the database can answer questions about them.</li>
          <li>
            Your questions, the SQL, the results and your definitions, so you can reopen an answer
            from <Link to="/history">History</Link>.
          </li>
          <li>
            One cookie with a random id. It connects this browser to its own files and answers. There
            is no account, and we don&apos;t ask for your name or email.
          </li>
        </ul>
        <p>Another browser can&apos;t open your files or answers.</p>
      </section>
      <section className="paper">
        <h2>What the AI sees</h2>
        <p>
          When you ask in your own words, an outside AI provider receives your question, the table
          names, the column names and types, and your definitions. It never receives your rows or any
          value from a cell. So don&apos;t type private details into a question or a definition.
        </p>
        <p>
          Suggested questions for the sample shop, Choose from menus and Check my SQL don&apos;t use
          the AI at all.
        </p>
      </section>
      <section className="paper">
        <h2>When files are deleted</h2>
        <p>
          24 hours after you first add them, or at once when you choose Delete now on the{' '}
          <Link to="/data">Data page</Link>, which also shows the exact time. Every answer about
          those files goes with them.
        </p>
        <p>
          Answers about the sample shop are kept for up to 30 days, along with the cookie&apos;s
          record on our side.
        </p>
      </section>
    </div>
  )
}
