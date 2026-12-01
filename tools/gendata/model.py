"""Shared types for the data generator."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

Key = int | str


class GenError(Exception):
    """A generator failure that is reported as `error: <message>`."""


@dataclass(frozen=True)
class SourceData:
    name: str
    tables: dict[str, dict[Key, dict[str, Any]]]
    # table -> fields this source supplies
    provides: dict[str, frozenset[str]]
    # tables that supply only some records, and only the fields present in each record
    partial: frozenset[str] = frozenset()
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Recipe:
    spell: int
    item: int
    profession: str
    yield_min: int
    yield_max: int
    reagents: tuple[tuple[int, int], ...]


def make_path(table: str, key: Key, field: str | None = None) -> str:
    """`Crates.248690.favor` or `Recipes.22331`."""
    base = f"{table}.{key}"
    return base if field is None else f"{base}.{field}"
