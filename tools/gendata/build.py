"""Build pipeline: sources -> compare -> tracked set -> emitted Data/*.lua, plus stamp and verify."""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import sources
from .adapters import hand, warlune, waylay
from .cli import needed_sources
from .compare import Problem, Resolved, resolve
from .luaemit import emit_file
from .luaread import read_data_file
from .model import GenError, make_path
from .overrides import parse_overrides
from .sources import sha256_text
from .tracked import build_tracked

GENERATED = ("Meta", "Crates", "Writs", "Rewards", "Recipes", "Vendor", "Tracked", "AHZones", "Fees")
GENERATOR = "tools/gen_data.py 1"
RESOLVED_TABLES = ("Crates", "Writs", "Rewards")
_STAMP_LINE = re.compile(r"^-- Stamp: (\S+)$", re.MULTILINE)


@dataclass
class BuildResult:
    files: dict[str, str] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stamp: str = ""
    counts: dict[str, int] = field(default_factory=dict)
    recipe_source: str = "none"


def read_text(path: Path) -> str:
    return Path(path).read_bytes().decode("utf-8").replace("\r\n", "\n")


def _short(text: str) -> str:
    return sha256_text(text)[:12]


def compute_stamp(pins_doc: dict, hand_text: str, overrides_text: str, recipe_source: str) -> str:
    used = {}
    for name in needed_sources(recipe_source):
        s = pins_doc["sources"][name]
        used[name] = {"ref": s["ref"], "files": s["files"]}
    canon = {
        "generator": 1,
        "recipeSource": recipe_source,
        "sources": used,
        "hand": sha256_text(hand_text),
        "overrides": sha256_text(overrides_text),
    }
    blob = json.dumps(canon, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def emit_records(table: str, res: Resolved) -> dict:
    """Merged records plus a per-record `conf` from `Resolved.conf`.

    A field label is emitted only when the field is in the record; a record label (`Table.key`)
    only when the record is kept, as `conf.record`. An empty conf is omitted.
    """
    labels: dict[str, dict[str, str]] = {}
    for path, label in res.conf.items():
        parts = path.split(".", 2)
        if parts[0] != table or len(parts) < 2:
            continue
        labels.setdefault(parts[1], {})["record" if len(parts) == 2 else parts[2]] = label
    out = {}
    for key, rec in res.records.items():
        merged = dict(rec)
        conf = {}
        for f, label in labels.get(str(key), {}).items():
            if f == "record" or f in rec:
                conf[f] = label
        if conf:
            merged["conf"] = conf
        out[key] = merged
    return out


def _copy_with_conf(table: str, data: dict, conf_for) -> dict:
    out = {}
    for key, rec in data.items():
        merged = dict(rec)
        conf = {}
        for f in rec:
            label = conf_for(make_path(table, key, f))
            if label != "C":
                conf[f] = label
        if conf:
            merged["conf"] = conf
        out[key] = merged
    return out


def build(*, sources_file: Path, cache: Path, data_dir: Path, hand_file: Path,
          recipe_source: str | None = None, verify_hashes: bool = True) -> BuildResult:
    doc, pins = sources.load_pins(sources_file)
    mode = recipe_source if recipe_source is not None else doc.get("recipeSource", "none")
    if mode == "wago":
        raise GenError("recipe source wago: not built yet (Task 10)")
    if mode != "none":
        raise GenError(f"unknown recipe source {mode}; use none or wago")

    names = needed_sources(mode)
    for name in names:
        if name not in pins:
            raise GenError(f"source not in {sources_file}: {name}")
    for name in names:
        sources.require_cached(pins[name], cache, verify=verify_hashes)

    def root(name: str) -> Path:
        return Path(cache) / name / pins[name].ref

    wl = warlune.load_catalog(root("warlune"))
    wy = waylay.load(root("waylay"))
    hd = hand.load(hand_file)

    ov_path = Path(data_dir) / "Overrides.lua"
    if not ov_path.is_file():
        raise GenError("Data/Overrides.lua not found; create it with the template in "
                       "tools/gendata/overrides.py")
    ov_text = read_text(ov_path)
    overrides = parse_overrides(ov_text)

    def conf_for(p: str) -> str:
        return hand.confidence_for(p, hd.confidence)

    resolved = {
        "Crates": resolve("Crates", [wl, wy], overrides, conf_for),
        "Writs": resolve("Writs", [wl, wy, hd.source], overrides, conf_for),
        "Rewards": resolve("Rewards", [wy, hd.source], overrides, conf_for),
    }

    problems: list[Problem] = []
    warnings: list[str] = []
    used: set[str] = set()
    for t in RESOLVED_TABLES:
        problems.extend(resolved[t].problems)
        warnings.extend(resolved[t].warnings)
        used |= resolved[t].used
    unused = sorted(p for p in overrides if p.split(".", 1)[0] not in RESOLVED_TABLES)
    unused_warnings = [f"override not used in recipe source {mode}: {p}" for p in unused]

    stamp = compute_stamp(doc, hand.load(hand_file).text, ov_text, mode)
    if problems:
        return BuildResult({}, problems, warnings + unused_warnings, stamp, {}, mode)

    crates = {k: dict(v) for k, v in resolved["Crates"].records.items()}
    writs = {k: dict(v) for k, v in resolved["Writs"].records.items()}
    rewards = resolved["Rewards"].records
    sealed = [rec["sealedWrit"] for _k, rec in sorted(rewards.items(), key=lambda kv: str(kv[0]))
              if "sealedWrit" in rec]
    tracked, tracked_warnings = build_tracked(crates, writs, sealed, {})
    warnings.extend(tracked_warnings)
    warnings.extend(unused_warnings)

    tables = {
        "Crates": emit_records("Crates", resolved["Crates"]),
        "Writs": emit_records("Writs", resolved["Writs"]),
        "Rewards": emit_records("Rewards", resolved["Rewards"]),
        "Recipes": {},
        "Vendor": {},
        "Tracked": tracked,
        "AHZones": _copy_with_conf("AHZones", hd.ah_zones, conf_for),
        "Fees": _copy_with_conf("Fees", hd.fees, conf_for),
    }
    counts = {t.lower(): len(tables[t]) for t in ("Crates", "Recipes", "Tracked", "Vendor", "Writs")}
    meta_sources = {"hand": _short(hd.text), "overrides": _short(ov_text)}
    for name in names:
        meta_sources[name] = pins[name].ref
    tables["Meta"] = {
        "clientBuild": wl.meta["clientBuild"],
        "counts": counts,
        "craftRoute": False,
        "generatedAt": doc["pinnedAt"],
        "generator": GENERATOR,
        "recipeSource": mode,
        "sources": meta_sources,
        "stamp": stamp,
    }
    files = {name: emit_file(name, tables[name], stamp) for name in GENERATED}
    return BuildResult(files, [], warnings, stamp, counts, mode)


def write_files(result: BuildResult, data_dir: Path) -> None:
    if set(result.files) != set(GENERATED):
        raise GenError("nothing to write: the build has problems")
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    for name in GENERATED:
        path = data_dir / f"{name}.lua"
        part = path.with_name(path.name + ".part")
        try:
            with part.open("w", encoding="utf-8", newline="\n") as f:
                f.write(result.files[name])
            os.replace(part, path)
        finally:
            if part.exists():
                part.unlink()


def verify(data_dir: Path, sources_file: Path, hand_file: Path) -> list[str]:
    data_dir = Path(data_dir)
    ov_path = data_dir / "Overrides.lua"
    if not ov_path.is_file():
        raise GenError("Data/Overrides.lua not found; create it with the template in "
                       "tools/gendata/overrides.py")
    ov_text = read_text(ov_path)
    parse_overrides(ov_text)
    meta_path = data_dir / "Meta.lua"
    if not meta_path.is_file():
        return []
    errors: list[str] = []
    texts = {}
    for name in GENERATED:
        p = data_dir / f"{name}.lua"
        if not p.is_file():
            errors.append(f"missing generated file: Data/{name}.lua")
        else:
            texts[name] = read_text(p)
    if "Meta" not in texts:
        return errors
    meta = read_data_file(texts["Meta"], "Meta", "Data/Meta.lua")
    want = meta.get("stamp")
    for name in GENERATED:
        if name not in texts:
            continue
        m = _STAMP_LINE.search(texts[name])
        got = m.group(1) if m else "(none)"
        if got != want:
            errors.append(f"stamp mismatch: Data/{name}.lua has {got}, Data/Meta.lua has {want}")
    doc, _pins = sources.load_pins(sources_file)
    now = compute_stamp(doc, hand.load(hand_file).text, ov_text, meta.get("recipeSource", "none"))
    if now != want:
        errors.append(f"stale data: Data/Meta.lua stamp {want} but sources, hand data and overrides "
                      f"give {now}; rerun gen_data.py build")
    return errors
