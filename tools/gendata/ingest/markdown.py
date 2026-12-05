"""The checklist document (docs/checklists/m1.md): Result cells, header lines and generated blocks.

The text keeps the line endings it was read with (CRLF in, CRLF out), so `git diff` shows only the changed lines.
"""
from __future__ import annotations

import re
from pathlib import Path

from gendata.model import GenError

from .model import Status


_CELLS: dict[str, str] = {
    "open": "not yet",
    "unattributed": "not yet (unattributed)",
    "needs you": "not yet (needs you)",
}


def cell_text(status: Status, build: str) -> str:
    """The Result cell for a row status."""
    if status == "pass":
        return f"[C] {build}"
    if status == "differs":
        return f"[C] {build} (corrected, see Findings)"
    if status in _CELLS:
        return _CELLS[status]
    raise GenError(f"unknown row status {status!r}")


def _split(line: str) -> tuple[str, str]:
    body = line.rstrip("\r\n")
    return body, line[len(body):]


def _flat(value: str) -> str:
    return value.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")


def _cells(body: str) -> list[str]:
    """Split on pipes that are not escaped (a pipe after an odd number of backslashes is escaped)."""
    parts: list[str] = []
    cur: list[str] = []
    slashes = 0
    for ch in body:
        if ch == "|" and slashes % 2 == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        slashes = slashes + 1 if ch == "\\" else 0
    parts.append("".join(cur))
    return parts


def _set_last_cell(body: str, value: str) -> str:
    parts = _cells(body)
    parts[-2] = " " + _flat(value).replace("\\", "\\\\").replace("|", "\\|") + " "
    return "|".join(parts)


def _first_cell(body: str) -> str | None:
    if not body.startswith("|"):
        return None
    parts = _cells(body)
    if len(parts) < 3 or parts[-1].strip():
        return None
    return parts[1].strip()


_MARK = re.compile(r"<!-- (/?)devwatch:([^ ]+) -->")


def update(text: str, *, cells: dict[str, str], header: dict[str, str], blocks: dict[str, list[str]]) -> str:
    """Set Result cells, header lines and the generated blocks between `devwatch` markers.

    Cells and headers are changed only outside the marker pairs. A key that matches no line is an error.
    """
    nl = "\r\n" if "\r\n" in text else "\n"
    out: list[str] = []
    inside: str | None = None
    seen_cells: set[str] = set()
    seen_header: set[str] = set()
    for line in text.splitlines(keepends=True):
        body, end = _split(line)
        m = _MARK.fullmatch(body.strip())
        if m:
            inside = None if m.group(1) else m.group(2)
        elif inside is None:
            key = _first_cell(body)
            if key is not None and key in cells:
                body = _set_last_cell(body, cells[key])
                seen_cells.add(key)
            else:
                for prefix, value in header.items():
                    if body.startswith(prefix):
                        body = prefix + " " + _flat(value)
                        seen_header.add(prefix)
                        break
        out.append(body + end)
    missing = [k for k in cells if k not in seen_cells] + [k for k in header if k not in seen_header]
    if missing:
        raise GenError("checklist: no line matches " + ", ".join(repr(k) for k in missing))
    for name, block in blocks.items():
        start, stop = f"<!-- devwatch:{name} -->", f"<!-- /devwatch:{name} -->"
        bodies = [_split(x)[0].strip() for x in out]
        if start not in bodies:
            raise GenError(f"checklist: marker {start} missing")
        i = bodies.index(start)
        if stop not in bodies[i + 1:]:
            raise GenError(f"checklist: marker {stop} missing")
        j = bodies.index(stop, i + 1)
        end = _split(out[i])[1] or nl
        if not _split(out[i])[1]:
            out[i] += end
        new: list[str] = []
        for entry in block:
            for part in (entry.splitlines() or [""]):
                new.append(part + end)
        out[i + 1:j] = new
    return "".join(out)


def write_if_changed(path: Path, text: str) -> bool:
    """Write `text` as UTF-8 bytes, exactly (no newline translation), only when the bytes differ."""
    data = text.encode("utf-8")
    if path.exists() and path.read_bytes() == data:
        return False
    path.write_bytes(data)
    return True
