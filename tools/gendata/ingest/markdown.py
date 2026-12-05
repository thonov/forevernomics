"""The checklist document (docs/checklists/m1.md): Result cells, header lines and generated blocks.

The text keeps the line endings it was read with (CRLF in, CRLF out), so `git diff` shows only the changed lines.
"""
from __future__ import annotations

import re
from pathlib import Path

from gendata.model import GenError

from .model import Status

_CELL_SPLIT = re.compile(r"(?<!\\)\|")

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


def _set_last_cell(body: str, value: str) -> str:
    parts = _CELL_SPLIT.split(body)
    parts[-2] = " " + value.replace("|", "\\|") + " "
    return "|".join(parts)


def _first_cell(body: str) -> str | None:
    if not body.startswith("|"):
        return None
    parts = _CELL_SPLIT.split(body)
    if len(parts) < 3 or parts[-1].strip():
        return None
    return parts[1].strip()


def update(text: str, *, cells: dict[str, str], header: dict[str, str], blocks: dict[str, list[str]]) -> str:
    """Set Result cells, header lines and the generated blocks between `devwatch` markers."""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    for line in lines:
        body, end = _split(line)
        key = _first_cell(body)
        if key is not None and key in cells:
            body = _set_last_cell(body, cells[key])
        else:
            for prefix, value in header.items():
                if body.startswith(prefix):
                    body = prefix + " " + value
                    break
        out.append(body + end)
    for name, block in blocks.items():
        start, stop = f"<!-- devwatch:{name} -->", f"<!-- /devwatch:{name} -->"
        bodies = [_split(x)[0].strip() for x in out]
        if start not in bodies:
            raise GenError(f"checklist: marker {start} missing")
        i = bodies.index(start)
        if stop not in bodies[i + 1:]:
            raise GenError(f"checklist: marker {stop} missing")
        j = bodies.index(stop, i + 1)
        if not _split(out[i])[1]:
            out[i] += nl
        out[i + 1:j] = [x + nl for x in block]
    return "".join(out)


def write_if_changed(path: Path, text: str) -> bool:
    """Write `text` as UTF-8 bytes, exactly (no newline translation), only when the bytes differ."""
    data = text.encode("utf-8")
    if path.exists() and path.read_bytes() == data:
        return False
    path.write_bytes(data)
    return True
