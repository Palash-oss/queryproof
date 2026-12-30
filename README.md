# QueryProof

AI can write a query that runs perfectly and still returns the wrong number. QueryProof will answer questions about your data, check the query behind each answer, and say how far to trust it.

**The AI never writes the number.** It writes a query, the database works out the number, and plain code decides the trust label.

## What works today

One question about an invented sample shop, answered from a query written in advance. The number comes from DuckDB through the API. No checks exist yet, so the answer is labelled "Check this".

Next: stopping anything that isn't a read, then catching rows counted twice. The full plan is in [docs/SPEC.md](docs/SPEC.md) and the [tickets](.scratch/queryproof/issues/).

## Run it

You need [Node 24](https://nodejs.org) and [uv](https://docs.astral.sh/uv/).

```
npm start
```

Then open http://127.0.0.1:5180. Ctrl+C stops it.

To run the same linting, type checks and tests as CI, after `npm start` has installed everything once:

```
npm run check
```

To run it as one container, the way it is deployed:

```
docker build -t queryproof .
docker run -p 8000:8000 queryproof
```

## Where things are

| Folder | What it holds |
|---|---|
| `backend/` | Python, FastAPI and DuckDB. Makes the sample shop and answers questions. |
| `frontend/` | React and TypeScript. Shows the answer as a working paper. |
| `docs/` | Specification, design, and the reasons behind decisions |
| `prototype/` | A throwaway version that shows the look and behaviour to aim for |
| `GLOSSARY.md` | One meaning per word, used in the code and the interface |

## Deploy

`render.yaml` describes the service for [Render](https://render.com). Choose New, then Blueprint, and pick this repository. The health check is at `/api/health`. On the free plan the site sleeps after 15 minutes without visitors and takes about a minute to wake.
