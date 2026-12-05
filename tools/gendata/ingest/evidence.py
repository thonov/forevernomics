"""Collect helper records and probe runs from a WTF folder; keep them in an append-only archive."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from gendata.luaread import read_saved_variables
from gendata.model import GenError
from gendata.sources import read_text

_FIELD = re.compile(r'([^\s=]+)=(?:"([^"]*)"|(\S*))')


def fn_fields(line: str) -> tuple[str, dict[str, str]]:
    """Split a probe line `FN <tag> k=v ...` into (tag, fields); values stay strings."""
    parts = line.split(None, 2)
    tag = parts[1] if len(parts) > 1 else ""
    rest = parts[2] if len(parts) > 2 else ""
    out: dict[str, str] = {}
    for m in _FIELD.finditer(rest):
        out[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
    return tag, out


def str_keys(v: Any) -> Any:
    """A copy of `v` with every dict key turned into str (recursing through dicts and lists)."""
    if isinstance(v, dict):
        return {str(k): str_keys(x) for k, x in v.items()}
    if isinstance(v, list):
        return [str_keys(x) for x in v]
    return v


def record_order(r: dict) -> tuple:
    """None-safe record ordering: by (t, key), records without t last."""
    return (r["t"] is None, r["t"] or 0, r["key"])


def _load(path: Path, var: str) -> dict:
    try:
        text = read_text(path)
    except OSError as e:
        raise GenError(f"{path}: cannot read ({e})") from e
    table = read_saved_variables(text, str(path)).get(var)
    if table is None:
        return {}
    if not isinstance(table, dict):
        raise GenError(f"{path}: {var} is not a table")
    return table


def _list(path: Path, table: dict, name: str) -> list:
    v = table.get(name) or []
    if isinstance(v, dict) and not v:
        return []
    if not isinstance(v, list):
        raise GenError(f"{path}: {name} is not a list")
    return [x for x in v if isinstance(x, dict)]


def _helper(path: Path) -> list[dict]:
    db = _load(path, "ForevernomicsDevDB")
    out = []
    for r in _list(path, db, "records"):
        char, realm, rid = r.get("char"), r.get("realm"), r.get("id")
        out.append({
            "key": f"{char}-{realm}|{rid}", "id": rid, "session": r.get("session"),
            "kind": r.get("kind"), "t": r.get("t"), "char": char, "realm": realm,
            "faction": r.get("faction"), "build": r.get("build"),
            "data": str_keys(r.get("data") or {}),
        })
    for e in _list(path, db, "errors"):
        data = {"msg": e.get("msg"), "stack": e.get("stack") or "", "count": e.get("count") or 1}
        for k in ("fnVersion", "helper"):
            if e.get(k) is not None:
                data[k] = e[k]
        out.append({
            "key": f"err|{e.get('id')}", "id": e.get("id"), "session": e.get("session"),
            "kind": "error", "t": e.get("t"), "build": e.get("build"),
            "char": None, "realm": None, "faction": None, "data": data,
        })
    return out


def _probes(path: Path, char: str, realm: str) -> list[dict]:
    out = []
    for run in _list(path, _load(path, "ForevernomicsChar"), "probeLog"):
        raw = run.get("lines")
        lines = [x for x in raw if isinstance(x, str)] if isinstance(raw, list) else []
        build = faction = None
        for ln in lines:
            tag, f = fn_fields(ln)
            if tag == "P00" and "build" in f:
                build = f["build"]
            elif tag == "P13" and "faction" in f:
                faction = f["faction"]
        t = run.get("t")
        digest = hashlib.sha256(json.dumps(lines).encode("utf-8")).hexdigest()[:8]
        out.append({
            "key": f"probe|{char}-{realm}|{t}|{digest}", "id": None, "session": None,
            "kind": "probe", "t": t, "char": char, "realm": realm, "faction": faction,
            "build": build, "data": str_keys({"args": run.get("args"), "lines": lines}),
        })
    return out


def collect(wtf: Path) -> list[dict]:
    """Every helper record/error and every probe run found under a WTF folder."""
    wtf = Path(wtf)
    out: list[dict] = []
    for p in sorted(wtf.glob("Account/*/SavedVariables/!ForevernomicsDev.lua")):
        out += _helper(p)
    for p in sorted(wtf.glob("Account/*/*/*/SavedVariables/Forevernomics.lua")):
        out += _probes(p, p.parents[1].name, p.parents[2].name)
    return out


class Archive:
    """Append-only evidence store: a key already present is never overwritten."""

    def __init__(self, path: Path, records: dict[str, dict] | None = None):
        self.path = Path(path)
        self._by_key: dict[str, dict] = records or {}

    @classmethod
    def load(cls, path: Path) -> "Archive":
        path = Path(path)
        if not path.exists():
            return cls(path)
        try:
            doc = json.loads(read_text(path))
        except OSError as e:
            raise GenError(f"{path}: cannot read ({e})") from e
        except json.JSONDecodeError as e:
            raise GenError(f"{path}: not valid JSON ({e})") from e
        if not isinstance(doc, dict) or doc.get("version") != 1 or not isinstance(doc.get("records"), dict):
            raise GenError(f"{path}: not an evidence archive (version 1)")
        return cls(path, doc["records"])

    def merge(self, records: list[dict]) -> list[str]:
        new: list[str] = []
        for r in records:
            k = r["key"]
            if k not in self._by_key:
                self._by_key[k] = json.loads(json.dumps(r))
                new.append(k)
        return new

    @property
    def records(self) -> list[dict]:
        ordered = sorted(self._by_key.values(), key=record_order)
        return [json.loads(json.dumps(r)) for r in ordered]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"version": 1, "records": self._by_key},
                          indent=1, sort_keys=True, ensure_ascii=True) + "\n"
        tmp = self.path.with_name(self.path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, self.path)
