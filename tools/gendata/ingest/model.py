"""Row model for the checklist judges: statuses, rows, actions, verdicts."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Iterable, Literal

if TYPE_CHECKING:
    from .context import Context

Status = Literal["pass", "differs", "open", "unattributed", "needs you"]
STATUSES: tuple[str, ...] = ("pass", "differs", "open", "unattributed", "needs you")

# strongest first
_PRECEDENCE = ("needs you", "differs", "pass", "unattributed", "open")


@dataclass(frozen=True)
class Choice:
    key: str
    label: str


@dataclass(frozen=True)
class Question:
    subject: str
    label: str
    choices: tuple[Choice, ...]


@dataclass(frozen=True)
class Action:
    kind: Literal["slash", "read", "answer", "passive"]
    args: str = ""
    questions: tuple[Question, ...] = ()
    reads: tuple[tuple[str, int], ...] = ()


@dataclass
class Verdict:
    status: Status
    note: str
    edits: list = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)
    carried: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Row:
    id: str
    label: str
    text: str
    section: str
    action: Action
    judge: Callable[["Context"], Verdict]


def combine(statuses: Iterable[Status]) -> Status:
    """Merge sub-results: needs you > differs > pass > unattributed > open."""
    seen = set(statuses)
    for s in _PRECEDENCE:
        if s in seen:
            return s  # type: ignore[return-value]
    return "open"


def as_list(v: Any) -> list:
    """A Lua list as saved by the game: [] for nil/{}, a list as is, a "1".."n" dict as its values."""
    if v is None or v == {}:
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        return [val for _, val in sorted(v.items(), key=lambda kv: int(kv[0]))]
    return [v]
