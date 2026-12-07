"""Row model for the checklist judges: statuses, rows, actions, verdicts."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from gendata.model import GenError
from typing import TYPE_CHECKING, Any, Callable, Iterable, Literal

if TYPE_CHECKING:
    from .context import Context

Status = Literal["pass", "differs", "open", "unattributed", "needs you"]
STATUSES: tuple[Status, ...] = ("pass", "differs", "open", "unattributed", "needs you")

_MARKER = re.compile(r"\{(?:item|currency|faction):(\d+)\}")


def item(item_id: int | str) -> str:
    """An item in helper text (row text, question and choice labels, notes): the helper shows the in-game
    item link in its place; plain() turns it back into the ID for the terminal report."""
    return f"{{item:{int(item_id)}}}"


def currency(currency_id: int | str) -> str:
    """A currency in helper text: the helper shows the in-game currency link."""
    return f"{{currency:{int(currency_id)}}}"


def faction(faction_id: int | str) -> str:
    """A faction in helper text: the helper shows the faction's in-game name (factions have no links)."""
    return f"{{faction:{int(faction_id)}}}"


def plain(text: str) -> str:
    """Helper text with each item(), currency() and faction() marker replaced by the ID."""
    return _MARKER.sub(r"\1", text)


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
    judge: Callable[[Context], Verdict]


def combine(statuses: Iterable[Status]) -> Status:
    """Merge sub-results: needs you > differs > pass > unattributed > open."""
    seen = set(statuses)
    unknown = seen - set(STATUSES)
    if unknown:
        raise GenError(f"unknown status {sorted(unknown)[0]!r}")
    for s in _PRECEDENCE:
        if s in seen:
            return s  # type: ignore[return-value]
    return "open"


def _int(v: Any) -> bool:
    """An int that is not a bool."""
    return isinstance(v, int) and not isinstance(v, bool)


def as_list(v: Any) -> list:
    """A Lua list as saved by the game: [] for nil/{}, a list as is, a dict keyed 1..n as its values."""
    if v is None or v == {}:
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        try:
            keys = {int(k): k for k in v}
        except (TypeError, ValueError):
            keys = {}
        if len(keys) == len(v) and set(keys) == set(range(1, len(v) + 1)):
            return [v[keys[i]] for i in range(1, len(v) + 1)]
    raise GenError(f"as_list: not a list: {repr(v)[:60]}")