# QueryProof

**Live site: https://queryproof-beta.vercel.app** · [How to test it](docs/HOW-TO-TEST.md)

AI can write a query that runs perfectly and still returns the wrong number. QueryProof answers questions about your data, checks the query behind each answer, shows you the rows that prove a problem, and says how far to trust the number.

In the built-in sample shop, a normal-looking query says sales were ₹19,40,358. Nothing fails. The real total is ₹8,32,054, because joining orders to their items counted many orders more than once.

**The AI never writes the number.** It writes a query, the database works out the number, and plain code decides the trust label.

## What it does

- **Ask in your own words.** Common questions are read without any AI. Harder ones go to Gemini. Every question is answered by two separate queries. If they disagree, you're told.
- **Check SQL from any AI.** Paste it and see what it counted twice, left out or misread, with a fix when one is safe.
- **Use your own CSVs.** Each file is checked for repeated rows, blanks, mixed spelling and more as soon as you add it.
- **Build a question from menus.** No SQL and no AI needed.
- **Say what your words mean.** For example, "sales" leaves out cancelled orders. Every answer is held to it.

## Trust labels

| Label | Meaning |
|---|---|
| Verified | Every check is fine, and a second query agrees |
| Checks passed | You pasted the SQL and every check is fine. There's no second query to compare. |
| Check this | There's a problem, a check couldn't be done, or the two queries disagree |
| Can't answer | The data doesn't contain it, or the query was stopped |

## What it can't catch

- A query that is valid but answers a different question. Two AI queries can also make the same mistake.
- A join on the wrong column, when the counts still look right.
- Queries it doesn't understand, such as most window functions. It says "Check this" instead of guessing.

## How well it works

On public data it hadn't seen before, the first run of the [benchmark](backend/benchmark/README.md) gave:

| Test | Result |
|---|---|
| Wrong queries caught | 25 of 30 |
| Correct queries wrongly flagged | 3 of 30 |
| Unanswerable questions refused | 10 of 10 |
| Questions answered right | 38 of 40 |
| Wrong answers marked Verified | 0 |

Know its limits. An AI agent wrote the cases, without reading the checks, and nobody has confirmed them by hand. On these questions Gemini was right just as often without checking, so this doesn't show that checking makes its answers more accurate. Some of the bugs it found have since been fixed. These scores are from before those fixes. The site's Test it page lists every miss.

## Run it

You need [Node 24](https://nodejs.org) and [uv](https://docs.astral.sh/uv/).

```
npm start
```

Then open http://127.0.0.1:5180. Ctrl+C stops it. The page updates as you edit it. After editing the backend, start it again.

Common typed questions work without an AI. For harder ones, copy `.env.example` to `.env` and add a free [Gemini key](https://aistudio.google.com/apikey). 

To run the same linting, type checks and tests as CI, after `npm start` has installed everything once:

```
npm run check
```

To run it as one container:

```
docker build -t queryproof .
docker run -p 8000:8000 queryproof
```

## Where things are

| Folder | What it holds |
|---|---|
| `backend/` | Python, FastAPI and DuckDB. Reads files, checks queries and picks the label. |
| `frontend/` | React and TypeScript. Shows the answer as a working paper. |
| `docs/` | Specification, design, and the reasons behind decisions |
| `prototype/` | A throwaway version that shows the look and behaviour to aim for |
| `GLOSSARY.md` | One meaning per word, used in the code and the interface |

## Privacy

The AI provider gets your question, the table and column names, and your definitions. It never gets your rows. Uploads are deleted after 24 hours, or as soon as you press Delete.

## Deploy

The live site runs on [Vercel](https://vercel.com). `vercel.json` describes it: the page is one service and the Python backend is another. Pushing to `main` is meant to deploy it again.

- `DATABASE_URL` points to a free Neon PostgreSQL database. It holds answers and uploaded files, because Vercel's servers don't keep files.
- `GEMINI_API_KEY` is optional. Without it, only harder typed questions stop working.
- `CRON_SECRET` protects the daily clean-up of expired files.
- Uploads are limited to 4 MB per request after the browser compresses them.

The `Dockerfile` runs the same app as one container anywhere else, and `render.yaml` sets it up on Render.
