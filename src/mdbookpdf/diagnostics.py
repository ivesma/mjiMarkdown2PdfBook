"""Collects non-fatal problems found while building a book.

Missing images, failed diagrams and broken links never stop a build. They are
recorded here, logged as they happen and summarised at the end. In ``strict``
mode the build fails if any were recorded.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field

log = logging.getLogger("mdbookpdf")


class MdBookPdfError(Exception):
    """A fatal, user-facing error (bad input, missing engine, ...)."""


@dataclass(frozen=True)
class Problem:
    code: str
    message: str
    source: str | None = None

    def __str__(self) -> str:
        where = f"{self.source}: " if self.source else ""
        return f"[{self.code}] {where}{self.message}"


@dataclass
class Diagnostics:
    problems: list[Problem] = field(default_factory=list)
    _seen: set[Problem] = field(default_factory=set, repr=False)

    def warn(self, code: str, message: str, source: str | None = None) -> None:
        problem = Problem(code, message, source)
        if problem in self._seen:
            return
        self._seen.add(problem)
        self.problems.append(problem)
        log.warning("%s", problem)

    @property
    def count(self) -> int:
        return len(self.problems)

    def summary(self) -> str:
        if not self.problems:
            return "no warnings"
        by_code = Counter(p.code for p in self.problems)
        parts = ", ".join(f"{n} {code}" for code, n in sorted(by_code.items()))
        return f"{self.count} warning(s): {parts}"
