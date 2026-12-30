"""Two fixed halves: tune on one, publish only the other. And the hash that proves a freeze."""

import hashlib
from pathlib import Path
from typing import Literal

from benchmark.shapes import Asked, Correct, Mistake

type Half = Literal["tune", "publish"]

HERE = Path(__file__).parent
# What decides a score. Changing any of these changes the hash.
FROZEN = ["cases", "data", "score.py", "shapes.py", "split.py", "truth.py"]


def half[Case: Mistake | Correct | Asked](cases: list[Case], which: Half) -> list[Case]:
    """Sort by kind, then by the hash of the name, and deal them out in turn.

    So each kind is shared evenly and nobody chooses which half a case lands in.
    """
    dealt = sorted(cases, key=lambda case: (_kind(case), _digest(case.name)))
    chosen = {case.name for case in dealt[which == "publish" :: 2]}
    return [case for case in cases if case.name in chosen]


def _kind(case: Mistake | Correct | Asked) -> str:
    match case:
        case Mistake():
            return str(case.expect)
        case Correct():
            return str(case.theme)
        case Asked():
            return f"{case.truth is None} {case.dataset}"


def _digest(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def cases_hash() -> str:
    """Line endings are evened out, because Git may change them on Windows."""
    digest = hashlib.sha256()
    for path in sorted(_frozen_files(), key=lambda path: path.relative_to(HERE).as_posix()):
        digest.update(path.relative_to(HERE).as_posix().encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def _frozen_files() -> list[Path]:
    files: list[Path] = []
    for name in FROZEN:
        path = HERE / name
        files += [path] if path.is_file() else [*path.rglob("*.py"), *path.rglob("*.csv")]
    return files
