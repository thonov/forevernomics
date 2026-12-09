"""Build pipeline: sources -> compare -> tracked set -> emitted Data/*.lua, plus stamp and verify."""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import sources
from .adapters import hand, warlune, wago, waylay
from .cli import needed_sources
from .compare import Problem, Resolved, resolve
from .hotfixes import HotfixLog, load_hotfixes
from .luaemit import emit_file
from .luaread import read_data_file
from .model import GenError, Recipe, SourceData, make_path
from .overrides import parse_overrides
from .sources import read_text, sha256_text
from .tracked import build_tracked, closure, recipes_by_item

GENERATED = ("Meta", "Crates", "Writs", "Rewards", "Recipes", "Vendor", "Tracked", "AHZones", "Fees")
GENERATOR = "tools/gen_data.py 1"
RESOLVED_TABLES = ("Crates", "Writs", "Rewards")
RECIPE_TABLES = ("Recipes", "Vendor")
# Recipes[spell] source field -> emitted variant field (design §2)
RECIPE_EMIT_NAMES = {"yieldMin": "yield"}
_STAMP_LINE = re.compile(r"^-- Stamp: (\S+)$", re.MULTILINE)


@dataclass
class BuildResult:
    files: dict[str, str] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stamp: str = ""
    counts: dict[str, int] = field(default_factory=dict)
    recipe_source: str = "none"


def _short(text: str) -> str:
    return sha256_text(text)[:12]


def compute_stamp(pins_doc: dict, hand_text: str, overrides_text: str, recipe_source: str,
                  hotfix_text: str = "") -> str:
    """The hotfix log joins the stamp only when it has text, and a pin's equivalent builds only when it lists
    some, so a missing file or list keeps older stamps valid."""
    used = {}
    for name in needed_sources(recipe_source):
        s = pins_doc["sources"][name]
        used[name] = {"ref": s["ref"], "files": s["files"]}
        if s.get("equivalent"):
            used[name]["equivalent"] = s["equivalent"]
    canon = {
        "generator": 1,
        "recipeSource": recipe_source,
        "sources": used,
        "hand": sha256_text(hand_text),
        "overrides": sha256_text(overrides_text),
    }
    if hotfix_text:
        canon["hotfixes"] = sha256_text(hotfix_text)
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


def _merged_recipes(res: Resolved) -> list[Recipe]:
    out = []
    for spell, rec in sorted(res.records.items()):
        try:
            out.append(Recipe(int(spell), rec["item"], rec["profession"], rec["yieldMin"], rec["yieldMax"],
                              tuple((r["item"], r["qty"]) for r in rec["reagents"])))
        except (KeyError, TypeError) as e:
            raise GenError(f"Recipes.{spell}: incomplete record after overrides ({e!r})") from e
    return out


def emit_recipes(res: Resolved, tracked: dict[int, dict]) -> dict[int, list[dict]]:
    """`Recipes[item]` = variants sorted by spell, for tracked items at levels 1-4 only.

    Labels follow the emitted names: `Recipes.<spell>.yieldMin` becomes `conf.yield` of that variant,
    `Recipes.<spell>` becomes its `conf.record`.
    """
    out: dict[int, list[dict]] = {}
    for spell, rec in sorted(emit_records("Recipes", res).items()):
        t = tracked.get(rec["item"])
        if t is None or not 1 <= t["level"] <= 4:
            continue
        variant = {"spell": spell, "profession": rec["profession"], "yield": rec["yieldMin"],
                   "yieldMax": rec["yieldMax"], "reagents": rec["reagents"]}
        if "conf" in rec:
            variant["conf"] = {RECIPE_EMIT_NAMES.get(f, f): label for f, label in rec["conf"].items()}
        out.setdefault(rec["item"], []).append(variant)
    return out


def _derive_writ_rep(writs: Resolved, rewards: Resolved) -> None:
    """`Writs[*].rep = Rewards[tier].rep`, with the tier value's label (sources no longer provide it)."""
    for key, rec in writs.records.items():
        tier = rec.get("tier")
        reward = rewards.records.get(tier) if isinstance(tier, str) else None
        if reward is None or "rep" not in reward:
            raise GenError(f"{make_path('Writs', key)}: no Rewards.{tier}.rep to take the writ rep from")
        rec["rep"] = reward["rep"]
        label = rewards.conf.get(make_path("Rewards", tier, "rep"))
        if label is not None:
            writs.conf[make_path("Writs", key, "rep")] = label


def _only(src: SourceData, table: str, items: set[int]) -> SourceData:
    kept = {k: v for k, v in src.tables.get(table, {}).items() if k in items}
    return SourceData(src.name, {table: kept}, src.provides, src.partial, src.meta)


def build(*, sources_file: Path, cache: Path, data_dir: Path, hand_file: Path,
          recipe_source: str | None = None, verify_hashes: bool = True,
          overrides_text: str | None = None, hotfix_file: Path | None = None) -> BuildResult:
    """Run the build. `overrides_text`, when given, is used instead of reading `Data/Overrides.lua`
    (ingest's candidate builds); the stamp is computed from it. `hotfix_file` (absent or None = empty
    log) is applied on top of the sources, below the overrides."""
    doc, pins = sources.load_pins(sources_file)
    mode = recipe_source if recipe_source is not None else doc.get("recipeSource", "none")
    if mode not in ("none", "wago"):
        raise GenError(f"unknown recipe source {mode}; use none or wago")

    names = needed_sources(mode)
    for name in names:
        if name not in pins:
            raise GenError(f"source not in {sources_file}: {name}")
    if mode == "wago":
        wago.check_forever(pins["wago"])
    for name in names:
        sources.require_cached(pins[name], cache, verify=verify_hashes)

    def root(name: str) -> Path:
        return Path(cache) / name / pins[name].ref

    wl = warlune.load_catalog(root("warlune"))
    wy = waylay.load(root("waylay"))
    hd = hand.load(hand_file)
    hf: HotfixLog = load_hotfixes(hotfix_file)

    if overrides_text is not None:
        ov_text = overrides_text
    else:
        ov_path = Path(data_dir) / "Overrides.lua"
        if not ov_path.is_file():
            raise GenError("Data/Overrides.lua not found; create it with the template in "
                           "tools/gendata/overrides.py")
        ov_text = read_text(ov_path)
    overrides = parse_overrides(ov_text)

    def conf_for(p: str) -> str:
        return hand.confidence_for(p, hd.confidence)

    resolved = {
        "Crates": resolve("Crates", [wl, wy], overrides, conf_for, hf),
        "Writs": resolve("Writs", [wl, wy, hd.source], overrides, conf_for, hf),
        "Rewards": resolve("Rewards", [wy, hd.source], overrides, conf_for, hf),
    }

    problems: list[Problem] = []
    warnings: list[str] = []
    for t in RESOLVED_TABLES:
        problems.extend(resolved[t].problems)
        warnings.extend(resolved[t].warnings)
    resolved_tables = RESOLVED_TABLES + (RECIPE_TABLES if mode == "wago" else ())
    unused = sorted(p for p in overrides if p.split(".", 1)[0] not in resolved_tables)
    unused_warnings = [f"override not used in recipe source {mode}: {p}" for p in unused]
    for h in hf.entries:
        unused_warnings.extend(f"hotfix {h.id} not used in recipe source {mode}: {s.path}"
                               for s in h.set if s.path.split(".", 1)[0] not in resolved_tables)

    stamp = compute_stamp(doc, hand.load(hand_file).text, ov_text, mode, hf.text)
    if problems:
        return BuildResult({}, problems, warnings + unused_warnings, stamp, {}, mode)

    _derive_writ_rep(resolved["Writs"], resolved["Rewards"])

    crates = {k: dict(v) for k, v in resolved["Crates"].records.items()}
    writs = {k: dict(v) for k, v in resolved["Writs"].records.items()}
    rewards = resolved["Rewards"].records
    sealed = [rec["sealedWrit"] for _k, rec in sorted(rewards.items(), key=lambda kv: str(kv[0]))
              if "sealedWrit" in rec]

    recipes_res = vendor_res = None
    by_item: dict[int, list[Recipe]] = {}
    if mode == "wago":
        # Recipes resolve before build_tracked and Vendor after it (Vendor is limited to tracked items).
        # Any problem skips the later stages, so nothing runs on unresolved data.
        roots = [opt["item"] for c in crates.values() for opt in c["options"]] +                 [w["item"] for w in writs.values()]
        wago_recipes = wago.load_recipes(root("wago"), hd.excluded_spells)
        warlune_recipes, warlune_vendor = warlune.load_recipes(root("warlune"), hd.excluded_spells)
        recipe_sources = []
        for name, recipes in (("wago", wago_recipes), ("warlune", warlune_recipes)):
            spells = closure(roots, recipes_by_item(recipes))
            recipe_sources.append(wago.recipes_source(name, recipes, spells))
        recipes_res = resolve("Recipes", recipe_sources, overrides, conf_for, hf)
        problems.extend(recipes_res.problems)
        warnings.extend(recipes_res.warnings)
        if not problems:
            by_item = recipes_by_item(_merged_recipes(recipes_res))

    if problems:
        return BuildResult({}, problems, warnings + unused_warnings, stamp, {}, mode)

    tracked, tracked_warnings = build_tracked(crates, writs, sealed, by_item)
    warnings.extend(tracked_warnings)

    if mode == "wago":
        itemsparse = wago.read_csv(root("wago") / "ItemSparse.csv", ["ID", "BuyPrice", "VendorStackCount"])
        wago_vendor = wago.vendor_source(itemsparse, hd.vendor_items)
        vendor_sources = [_only(src, "Vendor", set(tracked)) for src in (wago_vendor, warlune_vendor)]
        vendor_res = resolve("Vendor", vendor_sources, overrides, conf_for, hf)
        problems.extend(vendor_res.problems)
        warnings.extend(vendor_res.warnings)
        if problems:
            return BuildResult({}, problems, warnings + unused_warnings, stamp, {}, mode)
    warnings.extend(unused_warnings)

    tables = {
        "Crates": emit_records("Crates", resolved["Crates"]),
        "Writs": emit_records("Writs", resolved["Writs"]),
        "Rewards": emit_records("Rewards", resolved["Rewards"]),
        "Recipes": emit_recipes(recipes_res, tracked) if recipes_res else {},
        "Vendor": emit_records("Vendor", vendor_res) if vendor_res else {},
        "Tracked": tracked,
        "AHZones": _copy_with_conf("AHZones", hd.ah_zones, conf_for),
        "Fees": _copy_with_conf("Fees", hd.fees, conf_for),
    }
    counts = {t.lower(): len(tables[t]) for t in ("Crates", "Recipes", "Tracked", "Vendor", "Writs")}
    meta_sources = {"hand": _short(hd.text), "overrides": _short(ov_text)}
    if hf.text:
        meta_sources["hotfixes"] = _short(hf.text)
    for name in names:
        meta_sources[name] = pins[name].ref
    files = {name: emit_file(name, tables[name], stamp) for name in GENERATED if name != "Meta"}
    meta = {
        "clientBuild": pins["wago"].ref if mode == "wago" else wl.meta["clientBuild"],
        "counts": counts,
        "craftRoute": mode == "wago",
        "files": {name: _short(text) for name, text in files.items()},
        "generatedAt": doc["pinnedAt"],
        "generator": GENERATOR,
        "recipeSource": mode,
        "sources": meta_sources,
        "stamp": stamp,
    }
    if mode == "wago" and pins["wago"].equivalent:
        meta["equivalentBuilds"] = list(pins["wago"].equivalent)
    files["Meta"] = emit_file("Meta", meta, stamp)
    return BuildResult({name: files[name] for name in GENERATED}, [], warnings, stamp, counts, mode)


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


def verify(data_dir: Path, sources_file: Path, hand_file: Path, hotfix_file: Path | None = None) -> list[str]:
    """Check the generated Data/*.lua against Meta.lua and the current inputs.

    Every generated file must exist, carry Meta's stamp and match the content digest Meta records for it
    (so a hand edit is caught), and Meta's stamp must equal the stamp of the current sources.json pins,
    hand data, Overrides.lua and hotfix log. A data dir with no generated file at all passes (nothing built yet).
    """
    data_dir = Path(data_dir)
    ov_path = data_dir / "Overrides.lua"
    if not ov_path.is_file():
        raise GenError("Data/Overrides.lua not found; create it with the template in "
                       "tools/gendata/overrides.py")
    ov_text = read_text(ov_path)
    parse_overrides(ov_text)
    if not any((data_dir / f"{name}.lua").is_file() for name in GENERATED):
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
    digests = meta.get("files")
    if not isinstance(digests, dict):
        errors.append("stale data: Data/Meta.lua has no file digests; rerun gen_data.py build")
        digests = None
    for name in GENERATED:
        if name == "Meta" or name not in texts or digests is None:
            continue
        if digests.get(name) != _short(texts[name]):
            errors.append(f"edited generated file: Data/{name}.lua; put the change in Data/Overrides.lua "
                          "or tools/hand_data.json and rerun gen_data.py build")
    doc, _pins = sources.load_pins(sources_file)
    now = compute_stamp(doc, hand.load(hand_file).text, ov_text, meta.get("recipeSource", "none"),
                        load_hotfixes(hotfix_file).text)
    if now != want:
        errors.append(f"stale data: Data/Meta.lua stamp {want} but sources, hand data, overrides and "
                      f"hotfixes give {now}; rerun gen_data.py build")
    return errors
