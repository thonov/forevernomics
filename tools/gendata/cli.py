"""Command line for the data generator."""
from __future__ import annotations

import argparse
import time
import urllib.request
from pathlib import Path

from . import compare, sources
from .adapters import wago
from .luaread import read_data_file
from .model import GenError

REPO = Path(__file__).resolve().parents[2]


def default_paths() -> dict[str, Path]:
    return {
        "sources": REPO / "tools" / "sources.json",
        "cache": REPO / "tools" / ".cache",
        "data": REPO / "Data",
        "hand": REPO / "tools" / "hand_data.json",
        "hotfixes": REPO / "tools" / "hotfixes.json",
    }


def needed_sources(recipes: str) -> list[str]:
    names = ["warlune", "waylay"]
    if recipes == "wago":
        names.append("wago")
    return names


def cmd_fetch(args) -> int:
    doc, pins = sources.load_pins(args.sources)
    recipes = args.recipes or doc.get("recipeSource", "none")
    fetched = cached = 0
    hashes: dict[str, dict[str, str]] = {}
    names = needed_sources(recipes)
    for name in names:
        if name not in pins:
            raise GenError(f"source not in {args.sources}: {name}")
    if "wago" in names:
        wago.check_forever(pins["wago"])  # before any request, so a Classic build is never downloaded
    for name in names:
        if not args.update_pins:
            for f, want in pins[name].files.items():
                if want == "":
                    raise GenError(f"no pinned sha256 for {name} {f}; "
                                   "rerun fetch with --update-pins")
    for name in names:
        pin = pins[name]
        have = sum(1 for f in pin.files if sources.cache_path(args.cache, pin, f).exists())
        cached += have
        fetched += len(pin.files) - have
        hashes[name] = sources.fetch(
            pin, args.cache, opener=urllib.request.urlopen, sleep=time.sleep,
            clock=time.monotonic, update_pins=args.update_pins)
    print(f"fetched {fetched}, cached {cached}")
    if args.update_pins:
        sources.write_pins(args.sources, doc, hashes)
    return 0


def cmd_build(args) -> int:
    from . import build as bld  # build imports needed_sources from this module

    result = bld.build(sources_file=args.sources, cache=args.cache, data_dir=args.data,
                       hand_file=args.hand, recipe_source=args.recipes,
                       verify_hashes=not args.no_verify_hashes, hotfix_file=args.hotfixes)
    for w in result.warnings:
        print(f"warning: {w}")
    if result.problems:
        print(compare.report(result.problems))
        todo = args.cache / "overrides-todo.txt"
        stubs = [compare.stub(p) for p in result.problems if p.kind == "MISMATCH"]
        todo.parent.mkdir(parents=True, exist_ok=True)
        with todo.open("w", encoding="utf-8", newline="\n") as f:
            f.write("".join(s + "\n" for s in stubs))
        print(f"{len(result.problems)} problems; stubs for new mismatches in {todo}; "
              f"{args.data} unchanged")
        return 1
    bld.write_files(result, args.data)
    print(f"wrote {len(result.files)} files to {args.data} "
          f"(stamp {result.stamp}, recipes {result.recipe_source}, tracked {result.counts['tracked']})")
    return 0


def cmd_verify(args) -> int:
    from . import build as bld

    errors = bld.verify(args.data, args.sources, args.hand, args.hotfixes)
    if errors:
        for e in errors:
            print(e)
        return 1
    meta = args.data / "Meta.lua"
    if meta.is_file():
        stamp = read_data_file(bld.read_text(meta), "Meta", "Data/Meta.lua")["stamp"]
        print(f"verify: ok (stamp {stamp})")
    else:
        print("verify: ok (no generated data yet)")
    return 0


def cmd_outdated(args) -> int:
    from . import outdated  # outdated imports build, which imports needed_sources from this module

    doc, pins = sources.load_pins(args.sources)
    report = outdated.check(doc, pins, cache=args.cache, data_dir=args.data, hand_file=args.hand,
                            hotfix_file=args.hotfixes, opener=urllib.request.urlopen, sleep=time.sleep,
                            clock=time.monotonic)
    for line in report.lines:
        print(line)
    return report.code


def cmd_ingest(args) -> int:
    from .ingest.run import IngestPaths, run_ingest  # run imports REPO and default_paths from this module

    d = IngestPaths.defaults(args.wtf, args.milestone)
    paths = IngestPaths(
        wtf=args.wtf, sources=args.sources or d.sources, cache=args.cache or d.cache, data=args.data or d.data,
        hand=args.hand or d.hand, state=args.state or d.state, checklist_md=args.checklist_md or d.checklist_md,
        checklist_lua=args.checklist_lua or d.checklist_lua, verify_hashes=not args.no_verify_hashes,
        hotfixes=args.hotfixes or d.hotfixes)
    code, report = run_ingest(paths, args.milestone)
    print(report)
    return code


def build_parser() -> argparse.ArgumentParser:
    d = default_paths()
    p = argparse.ArgumentParser(prog="gen_data.py")
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch", help="download the pinned source files into the cache")
    f.add_argument("--sources", type=Path, default=d["sources"])
    f.add_argument("--cache", type=Path, default=d["cache"])
    f.add_argument("--recipes", choices=["none", "wago"], default=None)
    f.add_argument("--update-pins", action="store_true")
    f.set_defaults(func=cmd_fetch)
    b = sub.add_parser("build", help="generate Data/*.lua from the cached sources")
    b.add_argument("--sources", type=Path, default=d["sources"])
    b.add_argument("--cache", type=Path, default=d["cache"])
    b.add_argument("--data", type=Path, default=d["data"])
    b.add_argument("--hand", type=Path, default=d["hand"])
    b.add_argument("--hotfixes", type=Path, default=d["hotfixes"])
    b.add_argument("--recipes", choices=["none", "wago"], default=None)
    b.add_argument("--no-verify-hashes", action="store_true")
    b.set_defaults(func=cmd_build)
    v = sub.add_parser("verify", help="check that every generated Data/*.lua exists, is unedited (content digest "
                                      "in Meta.lua) and carries the stamp of the current pins, hand data, "
                                      "Overrides.lua and hotfixes.json")
    v.add_argument("--sources", type=Path, default=d["sources"])
    v.add_argument("--data", type=Path, default=d["data"])
    v.add_argument("--hand", type=Path, default=d["hand"])
    v.add_argument("--hotfixes", type=Path, default=d["hotfixes"])
    v.set_defaults(func=cmd_verify)
    o = sub.add_parser("outdated", help="report a newer Forever client build (and whether it changes the "
                                        "generated data) and pinned upstream files that changed; exit 0 up to "
                                        "date, 4 something to do, 1 the check failed")
    for name in ("sources", "cache", "data", "hand", "hotfixes"):
        o.add_argument("--" + name, type=Path, default=d[name])
    o.set_defaults(func=cmd_outdated)
    i = sub.add_parser("ingest", help="judge the in-game checklist recordings, edit data, rebuild and report")
    i.add_argument("--wtf", type=Path, required=True)
    i.add_argument("--milestone", default="m1")
    for name in ("--sources", "--cache", "--data", "--hand", "--hotfixes", "--state", "--checklist-md",
                 "--checklist-lua"):
        i.add_argument(name, type=Path, default=None)
    i.add_argument("--no-verify-hashes", action="store_true")
    i.set_defaults(func=cmd_ingest)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except GenError as e:
        print(f"error: {e}")
        return 1
