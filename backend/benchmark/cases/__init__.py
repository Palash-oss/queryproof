"""Every case. Frozen: once a result has been seen, only a case whose own truth is wrong may change,
and README.md must say so."""

from benchmark.cases.correct import CORRECT
from benchmark.cases.mistakes import MISTAKES
from benchmark.cases.questions import QUESTIONS

__all__ = ["CORRECT", "MISTAKES", "QUESTIONS"]
