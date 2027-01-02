"""The home page's example: what the sample shop really answers, saved as a file.

The page shows it at once instead of waiting for a server to wake up and answer eight requests.
Nothing in it is written by hand. A test makes it again and fails when the file is out of date.

Write it with: uv run python -m queryproof.home_example
"""

import json
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from queryproof import answerer, datasets, engine, file_check, samples
from queryproof.ai import Ai, AiSettings
from queryproof.answerer import Helpers, Question
from queryproof.answers import Answer, public
from queryproof.models import Result

QUESTION = "What are our total sales?"
FILE = Path(__file__).parents[3] / "frontend" / "src" / "home" / "example.json"
# Enough rows to hold one whole repeated order.
ROWS = 12


def make() -> dict[str, Any]:
    shop, definitions = datasets.sample(), samples.starting_definitions()
    helpers = Helpers(Ai(AiSettings()), nullcontext, lambda: None)
    events = list(answerer.answer(shop, definitions, Question(QUESTION), helpers))
    answer = events[-1].data
    assert isinstance(answer, Answer) and answer.first is not None
    evidence = {check.id: check.evidence_sql for check in answer.first.checks}

    def rows(check: str) -> Result:
        sql = evidence[check]  # type: ignore[index]
        assert sql
        with engine.connect(shop) as db:
            return engine.run(db, sql, max_rows=ROWS)

    sent = public(answer)
    # These change with every run and say nothing about the example.
    for name in ("id", "ms", "created_at"):
        del sent[name]
    spelling = next(f for f in file_check.check_files(shop) if f.kind == "mixed_spelling")
    made = {
        "answer": sent,
        "counted_twice": rows("counted_twice"),
        "left_out": rows("left_out"),
        "spelling": spelling.finding,
        "city": datasets.column_profile(shop, "customers", "city"),
        "order_date": datasets.column_profile(shop, "orders", "order_date"),
        "status": datasets.column_profile(shop, "orders", "status"),
        "order_columns": [
            column.name
            for table in datasets.describe(shop)
            if table.name == "orders"
            for column in table.columns
        ],
    }
    example: dict[str, Any] = public(made)
    return example


if __name__ == "__main__":
    text = json.dumps(make(), ensure_ascii=False, indent=1)
    FILE.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {FILE}")
