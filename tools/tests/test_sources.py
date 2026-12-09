import dataclasses
import hashlib
import json
import urllib.error
from pathlib import Path

import pytest

from gendata import cli
from gendata.model import GenError
from gendata.sources import (
    Pin,
    cache_path,
    fetch,
    load_pins,
    require_cached,
    sha256_text,
    url_for,
    write_pins,
)

REPO = Path(__file__).resolve().parents[2]
SOURCES = REPO / "tools" / "sources.json"


def sha(b):
    return hashlib.sha256(b).hexdigest()


T = Pin("t", "github", "r", files={"a": sha(b"A"), "b": sha(b"B")}, repo="o/r")


class Resp:
    status = 200

    def __init__(self, data, fail=False):
        self._data = data
        self._fail = fail

    def read(self):
        if self._fail:
            raise OSError("boom")
        return self._data

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Opener:
    def __init__(self, bodies=None, error=None, fail_read=False):
        self.bodies = bodies or {"/a": b"A", "/b": b"B"}
        self.error = error
        self.fail_read = fail_read
        self.calls = []

    def __call__(self, req, timeout=None):
        self.calls.append((req, timeout))
        if self.error:
            raise self.error
        url = req.full_url
        for suffix, body in self.bodies.items():
            if url.endswith(suffix):
                return Resp(body, self.fail_read)
        raise AssertionError(url)


def run_fetch(pin, cache, opener, clock=None, **kw):
    sleeps = []
    times = iter(clock if clock is not None else [0.0, 100.0, 200.0, 300.0])
    result = fetch(pin, cache, opener=opener, sleep=sleeps.append,
                   clock=lambda: next(times), **kw)
    return result, sleeps


def leftovers(cache):
    return [p for p in cache.rglob("*") if p.suffix == ".part"]


def test_load_pins_reads_sources_json():
    doc, pins = load_pins(SOURCES)
    assert doc["recipeSource"] in ("none", "wago")
    assert pins["warlune"].ref == "92c6316feb6298f270b40966c73472d2c21e6ba8"
    assert pins["waylay"].files["data/writs.json"] == \
        "8956cc59d07de39a7064822304da59df00f56acdcb2f4b828037c2ef75c86deb"


def test_github_raw_url():
    _, pins = load_pins(SOURCES)
    assert url_for(pins["warlune"], "data/catalog.json") == (
        "https://raw.githubusercontent.com/Warlune/forever-waylaid-addon/"
        "92c6316feb6298f270b40966c73472d2c21e6ba8/data/catalog.json")


def test_wago_url():
    pin = Pin("wago", "wago-db2", "1.60.1.71139", {}, product="wowf")
    assert url_for(pin, "SpellReagents.csv") == \
        "https://wago.tools/db2/SpellReagents/csv?version=1.60.1.71139&locale=enUS"


def test_cache_path(tmp_path):
    _, pins = load_pins(SOURCES)
    assert cache_path(tmp_path, pins["warlune"], "data/catalog.json") == \
        tmp_path / "warlune" / "92c6316feb6298f270b40966c73472d2c21e6ba8" / "data" / "catalog.json"


def test_fetch_skips_cached_files(tmp_path):
    only_a = dataclasses.replace(T, files={"a": T.files["a"]})
    p = cache_path(tmp_path, only_a, "a")
    p.parent.mkdir(parents=True)
    p.write_bytes(b"A")
    opener = Opener()
    result, sleeps = run_fetch(only_a, tmp_path, opener)
    assert opener.calls == []
    assert result == {"a": sha(b"A")}
    assert sleeps == []


def test_fetch_waits_between_requests(tmp_path):
    opener = Opener()
    result, sleeps = run_fetch(T, tmp_path, opener, clock=[0.0, 1.0])
    assert sleeps == [2.0]
    assert result == {"a": sha(b"A"), "b": sha(b"B")}
    assert cache_path(tmp_path, T, "b").read_bytes() == b"B"


def test_fetch_rate_limit_uses_actual_send_time(tmp_path):
    pin = Pin("t", "github", "r", files={"a": sha(b"A"), "b": sha(b"B"), "c": sha(b"C")},
              repo="o/r")
    opener = Opener({"/a": b"A", "/b": b"B", "/c": b"C"})
    _, sleeps = run_fetch(pin, tmp_path, opener, clock=[0.0, 1.0, 3.5])
    assert sleeps == [2.0, 2.5]


def test_cli_fetch_unpinned_fails_before_any_request(tmp_path, monkeypatch, capsys):
    src = tmp_path / "sources.json"
    src.write_text(json.dumps(_doc(waylay={"b": sha(b"B")})), encoding="utf-8")
    opener = Opener()
    monkeypatch.setattr(cli.urllib.request, "urlopen", opener)
    rc = cli.main(["fetch", "--sources", str(src), "--cache", str(tmp_path / "c"),
                   "--recipes", "wago"])
    assert rc == 1
    assert capsys.readouterr().out.strip() == \
        "error: no pinned sha256 for wago c.csv; rerun fetch with --update-pins"
    assert opener.calls == []


def test_fetch_sends_user_agent_and_timeout(tmp_path):
    opener = Opener()
    run_fetch(T, tmp_path, opener)
    req, timeout = opener.calls[0]
    assert req.get_header("User-agent") == "gen_data.py/1 (python-urllib)"
    assert timeout == 60


def test_fetch_rejects_sha_mismatch(tmp_path):
    opener = Opener({"/a": b"X", "/b": b"B"})
    with pytest.raises(GenError) as e:
        run_fetch(T, tmp_path, opener)
    assert str(e.value).startswith(f"sha256 mismatch: t a (expected {sha(b'A')[:8]}")
    assert not cache_path(tmp_path, T, "a").exists()
    assert leftovers(tmp_path) == []


def test_fetch_needs_update_pins_for_unpinned_files(tmp_path):
    pin = Pin("wago", "wago-db2", "1.60.1.71139", {"SpellReagents.csv": ""}, product="wowf")
    opener = Opener({"SpellReagents/csv?version=1.60.1.71139&locale=enUS": b"id\n1\n"})
    with pytest.raises(GenError) as e:
        run_fetch(pin, tmp_path, opener)
    assert str(e.value) == \
        "no pinned sha256 for wago SpellReagents.csv; rerun fetch with --update-pins"
    assert opener.calls == []
    result, _ = run_fetch(pin, tmp_path, opener, update_pins=True)
    assert result == {"SpellReagents.csv": sha(b"id\n1\n")}
    assert cache_path(tmp_path, pin, "SpellReagents.csv").read_bytes() == b"id\n1\n"


def test_fetch_http_error(tmp_path):
    err = urllib.error.HTTPError("http://x/a", 404, "Not Found", {}, None)
    opener = Opener(error=err)
    with pytest.raises(GenError) as e:
        run_fetch(T, tmp_path, opener)
    msg = str(e.value)
    assert "HTTP 404" in msg
    assert "https://raw.githubusercontent.com/o/r/r/a" in msg
    assert leftovers(tmp_path) == []


def test_fetch_failure_leaves_no_partial_file(tmp_path):
    opener = Opener(fail_read=True)
    with pytest.raises(GenError) as e:
        run_fetch(T, tmp_path, opener)
    assert str(e.value).startswith("download failed: t a: ")
    assert not cache_path(tmp_path, T, "a").exists()
    assert leftovers(tmp_path) == []


def reset_wago(doc):
    for k in doc["sources"]["wago"]["files"]:
        doc["sources"]["wago"]["files"][k] = ""


def test_write_pins_fills_only_empty_hashes(tmp_path):
    old = json.loads(SOURCES.read_text(encoding="utf-8"))
    reset_wago(old)
    p = tmp_path / "sources.json"
    p.write_text(json.dumps(old, indent=2, ensure_ascii=False) + "\n",
                 encoding="utf-8", newline="\n")
    doc, _ = load_pins(p)
    write_pins(p, doc, {"wago": {"ItemSparse.csv": "ab"}, "warlune": {"data/catalog.json": "cd"}})
    raw = p.read_bytes()
    assert b"\r" not in raw
    new = json.loads(raw.decode("utf-8"))
    old["sources"]["wago"]["files"]["ItemSparse.csv"] = "ab"
    assert new == old
    assert list(new["sources"]["wago"]["files"]) == list(old["sources"]["wago"]["files"])
    assert list(new["sources"]) == ["warlune", "waylay", "wago"]
    assert list(new) == ["pinnedAt", "recipeSource", "sources"]


def test_require_cached_names_missing_file(tmp_path):
    _, pins = load_pins(SOURCES)
    with pytest.raises(GenError) as e:
        require_cached(pins["waylay"], tmp_path)
    assert str(e.value) == "not in cache: waylay data/crates.json; run: py tools/gen_data.py fetch"


def test_require_cached_refuses_unpinned_file(tmp_path):
    pin = Pin("t", "github", "r", files={"a": ""}, repo="o/r")
    p = cache_path(tmp_path, pin, "a")
    p.parent.mkdir(parents=True)
    p.write_bytes(b"A")
    with pytest.raises(GenError) as e:
        require_cached(pin, tmp_path)
    assert str(e.value) == "no pinned sha256 for t a; rerun fetch with --update-pins"
    assert require_cached(pin, tmp_path, verify=False) == {"a": p}


def test_require_cached_rejects_changed_file(tmp_path):
    pin = Pin("t", "github", "r", files={"a": sha(b"A")}, repo="o/r")
    p = cache_path(tmp_path, pin, "a")
    p.parent.mkdir(parents=True)
    p.write_bytes(b"X")
    with pytest.raises(GenError) as e:
        require_cached(pin, tmp_path)
    assert str(e.value) == f"sha256 mismatch: t a (expected {sha(b'A')[:8]}, got {sha(b'X')[:8]})"
    assert require_cached(pin, tmp_path, verify=False) == {"a": p}


def test_sha256_text_ignores_crlf():
    assert sha256_text("a\r\nb\n") == sha256_text("a\nb\n")
    assert sha256_text("§") == hashlib.sha256("§".encode("utf-8")).hexdigest()


def test_cli_defaults_ignore_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.default_paths()["sources"] == REPO / "tools" / "sources.json"


def _doc(**files):
    return {"pinnedAt": "x", "recipeSource": "none", "sources": {
        "warlune": {"kind": "github", "repo": "o/w", "licence": "MIT", "ref": "r1",
                    "files": files.get("warlune", {"a": sha(b"A")})},
        "waylay": {"kind": "github", "repo": "o/y", "licence": "MIT", "ref": "r2",
                   "files": files.get("waylay", {"b": ""})},
        "wago": {"kind": "wago-db2", "product": "wowf", "ref": "1.60.1.1",
                 "licence": "x", "files": {"c.csv": ""}}}}


def test_cli_fetch_reports_counts_and_updates_pins(tmp_path, monkeypatch, capsys):
    src = tmp_path / "sources.json"
    src.write_text(json.dumps(_doc(), indent=2) + "\n", encoding="utf-8", newline="\n")
    cache = tmp_path / "cache"
    cached = cache / "warlune" / "r1" / "a"
    cached.parent.mkdir(parents=True)
    cached.write_bytes(b"A")
    opener = Opener({"/b": b"B"})
    monkeypatch.setattr(cli.urllib.request, "urlopen", opener)
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    rc = cli.main(["fetch", "--sources", str(src), "--cache", str(cache), "--update-pins"])
    assert rc == 0
    assert capsys.readouterr().out.strip() == "fetched 1, cached 1"
    new = json.loads(src.read_text(encoding="utf-8"))
    assert new["sources"]["waylay"]["files"]["b"] == sha(b"B")
    assert new["sources"]["wago"]["files"]["c.csv"] == ""


def test_cli_fetch_refuses_a_classic_wago_pin_before_any_request(tmp_path, monkeypatch, capsys):
    doc = _doc(warlune={"a": ""}, waylay={"b": ""})
    doc["sources"]["wago"].update(product="wow_classic_era", ref="1.15.8.1")
    src = tmp_path / "sources.json"
    src.write_text(json.dumps(doc), encoding="utf-8")

    def no_network(req, timeout=None):
        raise AssertionError("network")

    monkeypatch.setattr(cli.urllib.request, "urlopen", no_network)
    rc = cli.main(["fetch", "--sources", str(src), "--cache", str(tmp_path / "c"),
                   "--recipes", "wago", "--update-pins"])
    assert rc == 1
    assert capsys.readouterr().out.strip() == (
        "error: wago: wow_classic_era 1.15.8.1 is not a Forever build; "
        "Classic recipes are not allowed (design §6)")
    assert not (tmp_path / "c").exists()


def test_cli_fetch_reports_errors(tmp_path, capsys):
    src = tmp_path / "sources.json"
    src.write_text(json.dumps(_doc(warlune={"a": ""})), encoding="utf-8")
    rc = cli.main(["fetch", "--sources", str(src), "--cache", str(tmp_path / "c")])
    assert rc == 1
    assert capsys.readouterr().out.startswith("error: no pinned sha256 for warlune a")


# --- equivalent client builds ---

def _pins_file(tmp_path, wago_extra):
    doc = json.loads(SOURCES.read_text(encoding="utf-8"))
    doc["sources"]["wago"].update(wago_extra)
    p = tmp_path / "sources.json"
    p.write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    return p


def test_pin_without_equivalent_has_none(tmp_path):
    doc = json.loads(SOURCES.read_text(encoding="utf-8"))
    doc["sources"]["wago"].pop("equivalent", None)
    p = tmp_path / "sources.json"
    p.write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    _, pins = load_pins(p)
    assert pins["wago"].equivalent == () and pins["warlune"].equivalent == ()


def test_pin_reads_equivalent_builds(tmp_path):
    _, pins = load_pins(_pins_file(tmp_path, {"equivalent": ["1.60.1.71200", "1.60.1.71100"]}))
    assert pins["wago"].equivalent == ("1.60.1.71200", "1.60.1.71100")


@pytest.mark.parametrize("bad", ["1.60.1.71200", [""], [3], ["1.60.1.71200", "1.60.1.71200"]])
def test_pin_refuses_a_bad_equivalent_list(tmp_path, bad):
    with pytest.raises(GenError, match=r"sources.json: sources.wago.equivalent: "):
        load_pins(_pins_file(tmp_path, {"equivalent": bad}))


def test_pin_refuses_equivalent_on_a_non_wago_pin(tmp_path):
    doc = json.loads(SOURCES.read_text(encoding="utf-8"))
    doc["sources"]["warlune"]["equivalent"] = []
    p = tmp_path / "sources.json"
    p.write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    with pytest.raises(GenError, match="sources.warlune.equivalent: only a wago-db2 pin"):
        load_pins(p)


def test_pin_refuses_its_own_ref_as_equivalent(tmp_path):
    doc = json.loads(SOURCES.read_text(encoding="utf-8"))
    ref = doc["sources"]["wago"]["ref"]
    with pytest.raises(GenError, match="sources.wago.equivalent: lists the pinned build"):
        load_pins(_pins_file(tmp_path, {"equivalent": [ref]}))


def test_repo_wago_pin_is_71346_with_71309_equivalent():
    _doc, pins = load_pins(SOURCES)
    wago = pins["wago"]
    assert wago.ref == "1.60.1.71346"
    assert wago.equivalent == ("1.60.1.71309",)
