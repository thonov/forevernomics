"""Command line for the data generator."""
from __future__ import annotations

import argparse
import time
import urllib.request
from pathlib import Path

from . import sources
from .model import GenError

REPO = Path(__file__).resolve().parents[2]


def default_paths() -> dict[str, Path]:
    return {
        "sources": REPO / "tools" / "sources.json",
        "cache": REPO / "tools" / ".cache",
        "data": REPO / "Data",
        "hand": REPO / "tools" / "hand_data.json",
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
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except GenError as e:
        print(f"error: {e}")
        return 1
