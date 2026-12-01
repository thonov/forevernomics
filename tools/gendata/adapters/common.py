"""Shared JSON reading for the catalog adapters.

Every schema-drift error names the source, the file, the record and the field:
`<source> <file>: <record>: missing field '<f>'`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from ..model import GenError


@dataclass(frozen=True)
class Where:
    source: str
    file: str
    record: str | None = None

    def at(self, record: str) -> Where:
        return Where(self.source, self.file, record)

    def error(self, message: str) -> GenError:
        prefix = f"{self.source} {self.file}"
        if self.record is not None:
            prefix += f": {self.record}"
        return GenError(f"{prefix}: {message}")

    def load(self, root: Path) -> dict:
        path = Path(root) / self.file
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise self.error(f"cannot read: {e}") from e
        if not isinstance(doc, dict):
            raise self.error("expected a JSON object")
        return doc

    def field(self, obj: dict, name: str) -> Any:
        if name not in obj:
            raise self.error(f"missing field '{name}'")
        return obj[name]

    def object_field(self, obj: dict, name: str) -> dict:
        value = self.field(obj, name)
        if not isinstance(value, dict):
            raise self.error(f"field '{name}' is not an object")
        return value

    def list_field(self, obj: dict, name: str) -> list:
        value = self.field(obj, name)
        if not isinstance(value, list):
            raise self.error(f"field '{name}' is not a list")
        return value

    def integer(self, obj: dict, name: str, nullable: bool = False) -> int | None:
        """An integral JSON number as `int`; an integral float such as 20.0 is coerced."""
        value = self.field(obj, name)
        if value is None and nullable:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or (isinstance(value, float) and not value.is_integer()):
            raise self.error(f"field '{name}' is not an integer: {value!r}")
        return int(value)

    def records(self, doc: dict, list_name: str, kind: str, id_field: str) -> Iterator[tuple[int, dict, Where]]:
        """Yield (id, record, where) for each record of doc[list_name]; IDs must be unique."""
        seen: set[int] = set()
        for i, rec in enumerate(self.list_field(doc, list_name)):
            if not isinstance(rec, dict):
                raise self.at(f"{kind} #{i}").error("expected an object")
            rid = self.at(f"{kind} #{i}").integer(rec, id_field)
            if rid in seen:
                raise self.error(f"duplicate {kind} {rid}")
            seen.add(rid)
            yield rid, rec, self.at(f"{kind} {rid}")

    def options(self, rec: dict) -> list[dict[str, int]]:
        """Crate options as [{"item": itemId, "qty": qty}, ...] in source order."""
        out = []
        for i, opt in enumerate(self.list_field(rec, "options")):
            where = self.at(f"{self.record} options[{i}]")
            if not isinstance(opt, dict):
                raise where.error("expected an object")
            out.append({"item": where.integer(opt, "itemId"), "qty": where.integer(opt, "qty")})
        return out
