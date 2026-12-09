"""`gen_data.py ingest`: collect the helper's recordings, judge the checklist rows, edit, rebuild and report."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from gendata import build as build_mod
from gendata import checks, compare
from gendata.cli import REPO, default_paths
from gendata.luaread import read_data_file
from gendata.model import GenError
from gendata.sources import read_text

from . import checklist_lua, markdown
from .context import Context
from .edits import DELETE_TEXT, Editor
from .evidence import Archive, collect, record_order
from .model import Verdict, plain

EVIDENCE_LETTERS = ("A", "B", "C", "D", "E")
REBUILD_PREFIXES = ("stale data:", "stamp mismatch:", "missing generated file:")
MD_LABEL = "docs/checklists/{milestone}.md"
LUA_LABEL = "dev/!ForevernomicsDev/Checklist.lua"
SIGNOFF_ROW = "10"   # its judge is a placeholder; mod.finish sets it; never a follow-up


@dataclass(frozen=True)
class IngestPaths:
    wtf: Path
    sources: Path
    cache: Path
    data: Path
    hand: Path
    state: Path
    checklist_md: Path
    checklist_lua: Path
    verify_hashes: bool = True
    hotfixes: Path | None = None   # tools/hotfixes.json; None or a missing file = empty log

    @classmethod
    def defaults(cls, wtf: Path, milestone: str) -> "IngestPaths":
        d = default_paths()
        return cls(wtf=Path(wtf), sources=d["sources"], cache=d["cache"], data=d["data"], hand=d["hand"],
                   hotfixes=d["hotfixes"], state=REPO / "tools" / ".cache" / "devwatch",
                   checklist_md=REPO / "docs" / "checklists" / f"{milestone}.md",
                   checklist_lua=REPO / "dev" / "!ForevernomicsDev" / "Checklist.lua")


def _append(v: Verdict, text: str) -> None:
    v.note = f"{v.note}; {text}" if v.note else text


def _dedup(xs: list[str]) -> list[str]:
    return list(dict.fromkeys(xs))


def _verify(paths: IngestPaths) -> list[str]:
    try:
        return build_mod.verify(paths.data, paths.sources, paths.hand, paths.hotfixes)
    except GenError as e:
        return [str(e)]


def _stamp(data_dir: Path) -> str | None:
    meta = Path(data_dir) / "Meta.lua"
    if not meta.is_file():
        return None
    try:
        stamp = read_data_file(read_text(meta), "Meta", "Data/Meta.lua").get("stamp")
    except (GenError, OSError, AttributeError):
        return None
    return stamp if isinstance(stamp, str) else None


def _parent_status(children: list[str]) -> str:
    if any(s == "needs you" for s in children):
        return "needs you"
    if all(s in ("pass", "differs") for s in children) and any(s == "differs" for s in children):
        return "differs"
    if all(s == "pass" for s in children):
        return "pass"
    return "open"


def _json(v) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=True)


def _header(ctx: Context, data_dir: Path) -> dict[str, str]:
    header: dict[str, str] = {}
    sessions = sorted(ctx.all("session"), key=record_order)
    if sessions and sessions[-1].get("build"):
        header["- Client build (record from step 2):"] = f"`{sessions[-1]['build']}` (data `{ctx.build}`)"
    stamp = _stamp(data_dir)
    if stamp is not None:
        header["- Data stamp (`Data/Meta.lua`):"] = f"`{stamp}`"
    chars = [f"`{r['char']} ({r.get('faction') or '?'}, {r.get('realm') or '?'})`" for r in sessions if r.get("char")]
    if not chars:
        c = ctx.char()
        if c is not None:
            chars = [f"`{c['char']} ({c['faction']}, {c['realm']})`"]
    if chars:
        header["- Character(s) used:"] = ", ".join(_dedup(chars))
    return header


def _blocks(mod, verdicts: dict[str, Verdict], ledger: dict[str, dict]) -> dict[str, list[str]]:
    by_letter: dict[str, list[str]] = {x: [] for x in EVIDENCE_LETTERS}
    for row in mod.ROWS:
        v = verdicts.get(row.id)
        if v is None or not v.evidence:
            continue
        if row.section not in by_letter:
            raise GenError(f"row {row.id}: section {row.section} has no evidence block")
        by_letter[row.section] += [f"{row.id}: {plain(line)}" for line in v.evidence]
    blocks = {f"evidence-{x}": ["```", *_dedup(lines), "```"] for x, lines in by_letter.items()}

    order = {r.id: i for i, r in enumerate(mod.ROWS)}
    findings = []
    for key, e in sorted(((k, e) for k, e in ledger.items() if e.get("correct") and e.get("row") in order),
                         key=lambda ke: (order[ke[1]["row"]], ke[0])):
        old = "absent" if e.get("old") is None else _json(e["old"])
        new = "removed" if e.get("value") == DELETE_TEXT else _json(e.get("new"))
        findings.append(f"- [{e['confidence']}] {e['build']} {key}: {old} -> {new} (row {e['row']})")
    carried = []
    for row in mod.ROWS:
        v = verdicts.get(row.id)
        if v is not None:
            findings += [f"- {plain(t)}" for t in v.findings]
            carried += [f"- {plain(t)}" for t in v.carried]
    for row in mod.ROWS:
        status = _status(verdicts, row.id)
        v = verdicts.get(row.id)
        if v is not None and v.carried:   # the row's own carried lines already say what is left
            continue
        if row.id != SIGNOFF_ROW and status in ("open", "unattributed", "needs you"):
            carried.append(f"- M1 follow-up: row {row.id} {row.label} ({status})")
    blocks["findings"] = _dedup(findings)
    blocks["carried"] = _dedup(carried)
    return blocks


def _read_md(path: Path) -> str:
    """The checklist text with its line endings kept (never text mode: that turns CRLF into LF)."""
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise GenError(f"{path}: cannot read: {e}") from e
    if text.startswith("\ufeff"):
        raise GenError(f"{path}: starts with a UTF-8 BOM; save it as UTF-8 without BOM")
    return text


def _status(verdicts: dict[str, Verdict], row_id: str) -> str:
    v = verdicts.get(row_id)
    return v.status if v is not None else "open"


def _update_md(paths: IngestPaths, text: str, mod, ctx: Context, verdicts: dict[str, Verdict],
               ledger: dict[str, dict]) -> bool:
    status = {r.id: _status(verdicts, r.id) for r in mod.ROWS}
    cells = {rid: markdown.cell_text(s, ctx.build) for rid, s in status.items()}
    for parent, children in mod.MD_PARENTS.items():
        cells[parent] = markdown.cell_text(_parent_status([status[c] for c in children]), ctx.build)
    new = markdown.update(text, cells=cells, header=_header(ctx, paths.data), blocks=_blocks(mod, verdicts, ledger))
    return markdown.write_if_changed(paths.checklist_md, new)


def _write_lua(path: Path, text: str) -> bool:
    data = text.encode("utf-8")
    if path.is_file() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def _first_line(s) -> str:
    lines = str(s or "").splitlines()
    return lines[0] if lines else ""


def _error_line(r: dict) -> str:
    d = r.get("data") or {}
    stack = next((x.strip() for x in str(d.get("stack") or "").splitlines() if x.strip()), "")
    return "  %s | %s (Forevernomics %s, helper %s)" % (
        _first_line(d.get("msg")), stack, d.get("fnVersion") or "?", d.get("helper") or "?")


def _generated(data_dir: Path) -> dict[str, bytes | None]:
    out = {}
    for name in build_mod.GENERATED:
        p = Path(data_dir) / f"{name}.lua"
        out[name] = p.read_bytes() if p.is_file() else None
    return out


def run_ingest(paths: IngestPaths, milestone: str) -> tuple[int, str]:
    mod = checks.load(milestone)
    md_text = _read_md(paths.checklist_md)   # a missing or BOM checklist fails before anything is written

    # 1. evidence
    evidence_path = Path(paths.state) / "evidence.json"
    archive = Archive.load(evidence_path)
    new_keys = archive.merge(collect(paths.wtf))   # saved only once the report is built (step 7)
    records = archive.records
    by_key = {r["key"]: r for r in records}
    new = sorted((by_key[k] for k in new_keys), key=record_order)

    # 2. judge
    ctx = Context.load(records, paths.data, paths.hand, paths.hotfixes)
    verdicts: dict[str, Verdict] = {r.id: r.judge(ctx) for r in mod.ROWS if r.id != SIGNOFF_ROW}

    # 3. edits
    ed = Editor(ctx, paths, Path(paths.state) / "applied.json")
    for row in mod.ROWS:
        v = verdicts.get(row.id)
        if v is None:
            continue
        conflicts, any_correct = ed.apply(row.id, v.edits)
        if conflicts:
            v.status = "needs you"
            for c in conflicts:
                _append(v, c)
        elif v.status == "pass" and (any_correct or any(
                e.get("row") == row.id and e.get("correct") is True for e in ed.ledger.values())):
            v.status = "differs"

    # 4. write, rebuild, verify
    finish_error: str | None = None
    try:
        changed = ed.finish()
    except GenError as e:
        finish_error = str(e)
        changed = list(ed.written)
        for rid in _dedup([r for r, _ in ed.rolled_back]):
            v = verdicts.get(rid)
            if v is not None:
                v.status = "needs you"
                _append(v, f"BUILD failed: {finish_error}; run ingest again after fixing it")
    for rid, text in ed.dropped:
        v = verdicts.get(rid)
        if v is not None:
            v.status = "needs you"
            _append(v, text)
    mod.finish(ctx, verdicts)

    build_failed = finish_error is not None
    data_changed: list[str] = []
    if finish_error is not None:
        build_line = f"BUILD failed: {finish_error}"
    else:
        pre = _verify(paths)
        if changed or any(line.startswith(REBUILD_PREFIXES) for line in pre):
            try:
                res = build_mod.build(sources_file=paths.sources, cache=paths.cache, data_dir=paths.data,
                                      hand_file=paths.hand, verify_hashes=paths.verify_hashes,
                                      hotfix_file=paths.hotfixes)
            except GenError as e:
                build_failed, build_line = True, f"BUILD failed: {e}"
            else:
                if res.problems:
                    build_failed = True
                    build_line = "BUILD failed: " + "; ".join(compare.report(res.problems).splitlines())
                else:
                    before = _generated(paths.data)
                    build_mod.write_files(res, paths.data)
                    after = _generated(paths.data)
                    data_changed = [f"Data/{n}.lua" for n in build_mod.GENERATED if before[n] != after[n]]
                    build_line = f"BUILD ok (stamp {res.stamp})"
        else:
            build_line = "BUILD not needed"
    post = _verify(paths)
    verify_line = "VERIFY ok" if not post else "VERIFY failed: " + "; ".join(post)

    # 5. checklist markdown, 6. Checklist.lua
    md_error: str | None = None
    try:
        md_written = _update_md(paths, md_text, mod, ctx, verdicts, ed.ledger)
    except GenError as e:
        md_written, md_error = False, str(e)
    lua_written = _write_lua(Path(paths.checklist_lua),
                             checklist_lua.render(milestone, list(mod.ROWS), verdicts, mod.watch(ctx), ctx.build))

    # 7. report
    foreign = [r for r in new if r.get("build") is not None and r["build"] not in ctx.builds]
    head = f"ingest {milestone}: {len(new)} new records"
    if foreign:
        builds = ", ".join(sorted({r["build"] for r in foreign}))
        head += f" ({len(foreign)} from build {builds}, reported only)"
    lines = [head]
    for row in mod.ROWS:
        v = verdicts.get(row.id) or Verdict("open", "")
        text = f"{row.label}: {plain(v.note)}" if v.note else row.label
        lines.append(f"{v.status.upper():<12} {row.id:<5} {text}")
    errors = [r for r in new if r.get("kind") == "error"]
    if errors:
        lines.append(f"NEW LUA ERRORS ({len(errors)}); /fnd errors shows them with their stacks")
        lines += [_error_line(r) for r in errors]
    labels = list(changed) + data_changed
    if md_written:
        labels.append(MD_LABEL.format(milestone=milestone))
    if lua_written:
        labels.append(LUA_LABEL)
    lines.append("CHANGED " + (", ".join(_dedup(labels)) if labels else "nothing"))
    lines.append(build_line)
    lines.append(verify_line)
    if md_error is not None:
        lines.append(f"MD failed: {md_error}")
    report = "\n".join(lines)
    # the new records count as seen only now: a run that raised before this point reports them again next time
    archive.save()
    state = Path(paths.state)
    state.mkdir(parents=True, exist_ok=True)
    with open(state / "last-report.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write(report + "\n")
    code = 3 if (errors or build_failed or post or md_error is not None) else 0
    return code, report
