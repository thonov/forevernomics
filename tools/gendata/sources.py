"""Pinned sources: sources.json, the download cache and the network fetch."""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from .model import GenError

USER_AGENT = "gen_data.py/1 (python-urllib)"
TIMEOUT = 60


@dataclass(frozen=True)
class Pin:
    name: str
    kind: Literal["github", "wago-db2"]
    ref: str
    files: dict[str, str]
    repo: str | None = None
    product: str | None = None
    licence: str | None = None
    equivalent: tuple[str, ...] = ()   # older builds whose generated data is identical (wago pin)


def _equivalent(path, name: str, s: dict) -> tuple[str, ...]:
    where = f"{Path(path).name}: sources.{name}.equivalent"
    if "equivalent" in s and s.get("kind") != "wago-db2":
        raise GenError(f"{where}: only a wago-db2 pin can list equivalent builds")
    raw = s.get("equivalent", [])
    if not isinstance(raw, list):
        raise GenError(f"{where}: must be a list of build strings")
    for b in raw:
        if not isinstance(b, str) or not b:
            raise GenError(f"{where}: {b!r} is not a non-empty build string")
    if len(set(raw)) != len(raw):
        raise GenError(f"{where}: lists a build twice")
    if s.get("ref") in raw:
        raise GenError(f"{where}: lists the pinned build {s['ref']}")
    return tuple(raw)


def load_pins(path) -> tuple[dict, dict[str, Pin]]:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    pins = {}
    for name, s in doc["sources"].items():
        pins[name] = Pin(name, s["kind"], s["ref"], dict(s["files"]),
                         repo=s.get("repo"), product=s.get("product"),
                         licence=s.get("licence"), equivalent=_equivalent(path, name, s))
    return doc, pins


def write_pins(path, doc: dict, hashes: dict[str, dict[str, str]]) -> None:
    """Fill only the empty ("") hashes; everything else is rewritten unchanged."""
    for src, got in hashes.items():
        files = doc["sources"][src]["files"]
        for f, h in got.items():
            if f in files and files[f] == "":
                files[f] = h
    text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    Path(path).write_text(text, encoding="utf-8", newline="\n")


def url_for(pin: Pin, file: str) -> str:
    if pin.kind == "github":
        return f"https://raw.githubusercontent.com/{pin.repo}/{pin.ref}/{file}"
    table = file[:-4] if file.endswith(".csv") else file
    return f"https://wago.tools/db2/{table}/csv?version={pin.ref}&locale=enUS"


def cache_path(cache: Path, pin: Pin, file: str) -> Path:
    return Path(cache) / pin.name / pin.ref / file


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def read_text(path) -> str:
    """A UTF-8 text file (no BOM) with CRLF normalised to LF; bad encodings are a GenError naming the file."""
    data = Path(path).read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise GenError(f"{path}: not UTF-8 (byte {e.start}); save it as UTF-8 without BOM") from e
    if text.startswith("\ufeff"):
        raise GenError(f"{path}: starts with a UTF-8 BOM; save it as UTF-8 without BOM")
    return text.replace("\r\n", "\n")


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _mismatch(pin: Pin, file: str, expected: str, got: str) -> GenError:
    return GenError(f"sha256 mismatch: {pin.name} {file} "
                    f"(expected {expected[:8]}, got {got[:8]})")


def _unpinned(pin: Pin, file: str) -> GenError:
    return GenError(f"no pinned sha256 for {pin.name} {file}; "
                    "rerun fetch with --update-pins")


def _get(url: str, opener, headers: dict[str, str] | None = None, *, what: str | None = None,
         timeout: float = TIMEOUT) -> bytes:
    """GET `url` through `opener` with the generator's User-Agent and timeout; any failure is a GenError
    ("HTTP <code> <url>", or "download failed: <what or url>: <reason>")."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    resp = None
    try:
        resp = opener(req, timeout=timeout)
        status = getattr(resp, "status", 200)
        if status != 200:
            raise GenError(f"HTTP {status} {url}")
        return resp.read()
    except urllib.error.HTTPError as e:
        raise GenError(f"HTTP {e.code} {url}") from e
    except OSError as e:
        raise GenError(f"download failed: {what or url}: {e}") from e
    finally:
        close = getattr(resp, "close", None)
        if close:
            close()


def _download(pin: Pin, file: str, opener) -> bytes:
    return _get(url_for(pin, file), opener, what=f"{pin.name} {file}")


def fetch(pin: Pin, cache: Path, *, opener=urllib.request.urlopen,
          sleep: Callable[[float], None] = time.sleep,
          clock: Callable[[], float] = time.monotonic,
          min_interval: float = 3.0, update_pins: bool = False) -> dict[str, str]:
    """Download every file of `pin` that is not cached; return {file: sha256}."""
    if not update_pins:
        for file, want in pin.files.items():
            if want == "":
                raise _unpinned(pin, file)
    result: dict[str, str] = {}
    last: float | None = None
    for file, want in pin.files.items():
        path = cache_path(cache, pin, file)
        if path.exists():
            got = _sha_bytes(path.read_bytes())
            if want and got != want:
                raise _mismatch(pin, file, want, got)
            result[file] = got
            continue
        now = clock()
        if last is not None:
            wait = min_interval - (now - last)
            if wait > 0:
                sleep(wait)
                now += wait
        last = now
        data = _download(pin, file, opener)
        got = _sha_bytes(data)
        if want and got != want:
            raise _mismatch(pin, file, want, got)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        try:
            part.write_bytes(data)
            os.replace(part, path)
        except OSError as e:
            raise GenError(f"download failed: {pin.name} {file}: {e}") from e
        finally:
            if part.exists():
                part.unlink()
        result[file] = got
    return result


def require_cached(pin: Pin, cache: Path, verify: bool = True) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for file, want in pin.files.items():
        path = cache_path(cache, pin, file)
        if not path.exists():
            raise GenError(f"not in cache: {pin.name} {file}; "
                           "run: py tools/gen_data.py fetch")
        if verify:
            if want == "":
                raise _unpinned(pin, file)
            got = _sha_bytes(path.read_bytes())
            if got != want:
                raise _mismatch(pin, file, want, got)
        out[file] = path
    return out
