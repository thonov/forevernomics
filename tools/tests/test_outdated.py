"""`outdated`: newer Forever client builds and moved upstream files, all network calls faked."""
import hashlib
import json
import shutil
import urllib.error
from pathlib import Path

import pytest

from gendata import cli, outdated
from gendata.model import GenError
from gendata.sources import _get, load_pins
from test_sources import Opener

REPO = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures"
PIN = "1.60.1.70000"
WAGO_FIX = FIX / "cache" / "wago" / "1.60.1.fixture"
TABLES = ("SpellReagents.csv", "SpellEffect.csv", "SkillLineAbility.csv", "SpellName.csv", "ItemSparse.csv")
WARLUNE = "Warlune/forever-waylaid-addon/commits/HEAD"
WAYLAY = "tylxr59/Waylay/commits/HEAD"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def builds_body(*versions, product="wowf"):
    return json.dumps({product: [{"version": v, "created_at": "2026-12-09 00:58:00"} for v in versions],
                       "wow": [{"version": "11.0.7.99999"}]}).encode("utf-8")


def commit_body(sha_):
    return json.dumps({"sha": sha_, "commit": {"message": "x"}}).encode("utf-8")


class Env:
    """The fixture sources pinned at a numeric wago build, with every hash filled, plus a copy of the
    fixture data as the current `Data/`."""

    def __init__(self, tmp_path):
        self.cache = tmp_path / "cache"
        shutil.copytree(FIX / "cache", self.cache)
        (self.cache / "wago" / "1.60.1.fixture").rename(self.cache / "wago" / PIN)
        doc = json.loads((FIX / "sources.json").read_text(encoding="utf-8"))
        doc["sources"]["wago"]["ref"] = PIN
        doc["sources"]["wago"].pop("equivalent", None)
        for name, s in doc["sources"].items():
            for f in s["files"]:
                s["files"][f] = sha((self.cache / name / s["ref"] / f).read_bytes())
        self.doc = doc
        self.sources = tmp_path / "sources.json"
        self.sources.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")
        self.data = tmp_path / "Data"
        shutil.copytree(REPO / "tests" / "fixtures" / "data", self.data)
        self.sleeps = []
        self.t = 0.0

    def clock(self):
        self.t += 1.0
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s

    def check(self, opener):
        doc, pins = load_pins(self.sources)
        return outdated.check(doc, pins, cache=self.cache, data_dir=self.data, hand_file=FIX / "hand_data.json",
                              hotfix_file=FIX / "hotfixes.json", opener=opener, sleep=self.sleep,
                              clock=self.clock)

    def ref(self, name):
        return self.doc["sources"][name]["ref"]


def bodies(env, *, builds=None, heads=None, tables=None, raw=None):
    b = {"/api/builds": builds if builds is not None else builds_body("1.60.1.69000", PIN),
         WARLUNE: commit_body((heads or {}).get("warlune", env.ref("warlune"))),
         WAYLAY: commit_body((heads or {}).get("waylay", env.ref("waylay")))}
    for ver, files in (tables or {}).items():
        for f, data in files.items():
            b[f"/{f[:-4]}/csv?version={ver}&locale=enUS"] = data
    b.update(raw or {})
    return b


def fixture_tables():
    return {f: (WAGO_FIX / f).read_bytes() for f in TABLES}


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def test_up_to_date(env):
    opener = Opener(bodies(env))
    report = env.check(opener)
    assert report.code == 0
    assert report.lines == [f"outdated: up to date (wago {PIN}, warlune {env.ref('warlune')[:8]}, "
                            f"waylay {env.ref('waylay')[:8]})"]
    assert len(opener.calls) == 3


def test_requests_carry_user_agent_and_github_accept_header(env):
    opener = Opener(bodies(env))
    env.check(opener)
    for req, timeout in opener.calls:
        assert req.get_header("User-agent") == "gen_data.py/1 (python-urllib)"
        assert timeout == outdated.API_TIMEOUT == 15  # short, so an offline devwatch start does not hang
    gh = [req for req, _t in opener.calls if "api.github.com" in req.full_url]
    assert [r.full_url for r in gh] == [
        "https://api.github.com/repos/Warlune/forever-waylaid-addon/commits/HEAD",
        "https://api.github.com/repos/tylxr59/Waylay/commits/HEAD"]
    assert all(r.get_header("Accept") == "application/vnd.github+json" for r in gh)
    assert opener.calls[0][0].full_url == "https://wago.tools/api/builds"


def test_newer_build_with_identical_generated_data(env):
    new = "1.60.1.71346"
    opener = Opener(bodies(env, builds=builds_body(PIN, new, "1.60.1.71000"), tables={new: fixture_tables()}))
    report = env.check(opener)
    assert report.code == 4
    assert report.lines == [f"wago: new build {new} (pinned {PIN}): generated data unchanged; "
                            f"re-pin and list {PIN} under equivalent"]
    for f in TABLES:  # downloaded into the cache layout a later fetch uses
        assert (env.cache / "wago" / new / f).read_bytes() == (WAGO_FIX / f).read_bytes()
    assert not list(env.cache.rglob("*.part"))
    # the current data and pins are untouched
    assert json.loads(env.sources.read_text(encoding="utf-8")) == env.doc
    assert (env.data / "Meta.lua").read_bytes() == (REPO / "tests" / "fixtures" / "data" / "Meta.lua").read_bytes()


def test_table_downloads_keep_the_fetch_timeout(env):
    new = "1.60.1.71346"
    opener = Opener(bodies(env, builds=builds_body(new), tables={new: fixture_tables()}))
    env.check(opener)
    tables = [t for req, t in opener.calls if "/csv?" in req.full_url]
    assert tables and all(t == 60 for t in tables)


def test_wago_requests_are_spaced_like_fetch(env):
    new = "1.60.1.71346"
    opener = Opener(bodies(env, builds=builds_body(new), tables={new: fixture_tables()}))
    env.check(opener)
    wago_calls = [req.full_url for req, _t in opener.calls if "wago.tools" in req.full_url]
    assert len(wago_calls) == 1 + len(TABLES)
    # the fake clock moves 1 s per reading (plus any sleep), so each request to a host after the first waits
    # 2 s: five table downloads after the builds call, and the second GitHub API call
    assert env.sleeps == [2.0] * (len(TABLES) + 1)


def test_cached_tables_of_the_new_build_are_reused(env):
    new = "1.60.1.71346"
    shutil.copytree(WAGO_FIX, env.cache / "wago" / new)
    opener = Opener(bodies(env, builds=builds_body(new)))
    report = env.check(opener)
    assert report.code == 4
    assert "generated data unchanged" in report.lines[0]
    assert not any("/csv?" in req.full_url for req, _t in opener.calls)


def test_newer_build_with_a_changed_table(env):
    new = "1.60.1.71346"
    tables = fixture_tables()
    # Leaded Vial (3372): BuyPrice 200 -> 400 for a stack of 5; the fixture Overrides.lua holds an override
    # on its price, which now needs review
    assert tables["ItemSparse.csv"].count(b",10,200,5,1,1,") == 1
    tables["ItemSparse.csv"] = tables["ItemSparse.csv"].replace(b",10,200,5,1,1,", b",10,400,5,1,1,")
    assert tables["ItemSparse.csv"] != fixture_tables()["ItemSparse.csv"]
    opener = Opener(bodies(env, builds=builds_body(new), tables={new: tables}))
    report = env.check(opener)
    assert report.code == 4
    assert report.lines == [f"wago: new build {new} (pinned {PIN}): the build stops with 1 problem "
                            f"(REVIEW Vendor.3372.price); re-pin, rebuild and review"]


def test_newer_build_whose_generated_files_differ_from_data(env):
    new = "1.60.1.71346"
    vendor = env.data / "Vendor.lua"
    text = vendor.read_text(encoding="utf-8")
    assert "[3372] = { price = 40 }" in text
    vendor.write_text(text.replace("price = 40", "price = 41"), encoding="utf-8", newline="\n")
    report = env.check(Opener(bodies(env, builds=builds_body(new), tables={new: fixture_tables()})))
    assert report.code == 4
    assert report.lines == [f"wago: new build {new} (pinned {PIN}): changes Vendor; re-pin, rebuild and review"]


def test_stamp_and_line_ending_differences_are_not_changes(env):
    new = "1.60.1.71346"
    for f in env.data.glob("*.lua"):  # CRLF copies, as a Windows checkout may have them
        f.write_bytes(f.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    report = env.check(Opener(bodies(env, builds=builds_body(new), tables={new: fixture_tables()})))
    assert report.lines[0].endswith("generated data unchanged; re-pin and list 1.60.1.70000 under equivalent")


def test_a_classic_wago_pin_is_refused_before_any_request(env):
    env.doc["sources"]["wago"].update(product="wow_classic_era", ref="1.15.8.1")
    env.sources.write_text(json.dumps(env.doc), encoding="utf-8")
    opener = Opener(bodies(env))
    report = env.check(opener)
    assert report.code == 1
    assert report.lines[0].startswith("outdated: check failed: wago: wow_classic_era 1.15.8.1 is not a Forever")
    assert not any("wago.tools" in req.full_url for req, _t in opener.calls)


def test_non_forever_and_older_builds_are_ignored(env):
    builds = json.dumps({
        "wowf": [{"version": "1.61.0.99999"}, {"version": "2.60.1.99999"}, {"version": "1.60.1.69999"},
                 {"version": "1.60.1.beta"}, {"version": PIN}],
        "wow_classic_era": [{"version": "1.60.1.99999"}],
    }).encode("utf-8")
    report = env.check(Opener(bodies(env, builds=builds)))
    assert report.code == 0
    assert report.lines[0].startswith("outdated: up to date")


def test_builds_compare_numerically(env):
    # 1.60.1.100000 is newer than 1.60.1.70000 although it sorts lower as text
    new = "1.60.1.100000"
    opener = Opener(bodies(env, builds=builds_body("1.60.1.9", new), tables={new: fixture_tables()}))
    report = env.check(opener)
    assert report.code == 4
    assert report.lines[0].startswith(f"wago: new build {new} ")


def test_github_head_moved_with_same_files_lists_nothing(env):
    head = "f" * 40
    raw = {f"/{head}/{f}": (env.cache / "waylay" / env.ref("waylay") / f).read_bytes()
           for f in env.doc["sources"]["waylay"]["files"]}
    opener = Opener(bodies(env, heads={"waylay": head}, raw=raw))
    report = env.check(opener)
    assert report.code == 0
    assert report.lines[0].startswith("outdated: up to date")
    assert sum(1 for req, _t in opener.calls if "raw.githubusercontent.com" in req.full_url) == 3


def test_github_changed_file_is_listed(env):
    head = "e" * 40
    files = env.doc["sources"]["waylay"]["files"]
    raw = {f"/{head}/{f}": (env.cache / "waylay" / env.ref("waylay") / f).read_bytes() for f in files}
    raw[f"/{head}/data/writs.json"] = b'{"changed": true}'
    opener = Opener(bodies(env, heads={"waylay": head}, raw=raw))
    report = env.check(opener)
    assert report.code == 4
    assert report.lines == [f"waylay: data/writs.json changed upstream (pinned {env.ref('waylay')[:8]}, "
                            f"now {head[:8]})"]


class ErrOpener(Opener):
    """Raises the given error for URLs ending in a key of `errors`."""

    def __init__(self, bodies_, errors):
        super().__init__(bodies_)
        self.errors = errors

    def __call__(self, req, timeout=None):
        for suffix, err in self.errors.items():
            if req.full_url.endswith(suffix):
                self.calls.append((req, timeout))
                raise err
        return super().__call__(req, timeout)


def http_error(code):
    return urllib.error.HTTPError("http://x", code, "err", {}, None)


def test_http_error_fails_the_check(env):
    report = env.check(ErrOpener(bodies(env), {"/api/builds": http_error(404)}))
    assert report.code == 1
    assert report.lines[-1] == "outdated: check failed: HTTP 404 https://wago.tools/api/builds"


def test_no_network_fails_the_check_readably(env):
    report = env.check(Opener(error=urllib.error.URLError("getaddrinfo failed")))
    assert report.code == 1
    assert all(line.startswith("outdated: check failed: ") for line in report.lines)
    assert "getaddrinfo failed" in report.lines[0]


def test_github_rate_limit_names_the_limit(env):
    report = env.check(ErrOpener(bodies(env), {WAYLAY: http_error(403)}))
    assert report.code == 1
    assert report.lines == [
        "outdated: check failed: HTTP 403 https://api.github.com/repos/tylxr59/Waylay/commits/HEAD "
        "(GitHub rate limit? try again later)"]


def test_a_failure_does_not_hide_other_findings(env):
    head = "e" * 40
    raw = {f"/{head}/{f}": b"new" for f in env.doc["sources"]["warlune"]["files"]}
    report = env.check(ErrOpener(bodies(env, heads={"warlune": head}, raw=raw), {"/api/builds": http_error(500)}))
    assert report.code == 1
    assert report.lines[0] == "outdated: check failed: HTTP 500 https://wago.tools/api/builds"
    assert any(line.startswith("warlune: data/catalog.json changed upstream") for line in report.lines)


def test_an_unexpected_error_fails_only_its_check(env, monkeypatch):
    head = "e" * 40
    raw = {f"/{head}/{f}": b"new" for f in env.doc["sources"]["warlune"]["files"]}

    def broken(*a, **kw):
        raise ValueError("invalid literal for int() with base 10: 'x'")

    monkeypatch.setattr(outdated, "_changed_files", broken)
    new = "1.60.1.71346"
    report = env.check(Opener(bodies(env, builds=builds_body(new), heads={"warlune": head}, raw=raw,
                                     tables={new: fixture_tables()})))
    assert report.code == 1
    assert report.lines[0] == "outdated: check failed: ValueError: invalid literal for int() with base 10: 'x'"
    assert any(line.startswith("warlune: data/catalog.json changed upstream") for line in report.lines)


def test_hotfix_entries_the_new_build_matches_are_named(env, monkeypatch):
    from gendata import build as build_mod

    real = build_mod.waylay.load

    def caught_up(root):
        data = real(root)
        data.tables["Rewards"]["Journeyman"]["rep"] = 175
        return data

    monkeypatch.setattr(build_mod.waylay, "load", caught_up)
    hf = env.data.parent / "hotfixes.json"
    hf.write_text(json.dumps({"hotfixes": [{
        "id": "hf1", "at": "2026-12-09T01:09:00Z", "source": "notes url", "notes": "",
        "set": [{"path": "Rewards.Journeyman.rep", "value": 175, "confidence": "L", "was": "75"}],
        "affects": []}]}), encoding="utf-8")
    new = "1.60.1.71346"
    doc, pins = load_pins(env.sources)
    report = outdated.check(doc, pins, cache=env.cache, data_dir=env.data, hand_file=FIX / "hand_data.json",
                            hotfix_file=hf, opener=Opener(bodies(env, builds=builds_body(new),
                                                                 tables={new: fixture_tables()})),
                            sleep=env.sleep, clock=env.clock)
    assert report.code == 4
    assert report.lines[0].startswith(f"wago: new build {new} (pinned {PIN}): ")
    assert report.lines[0].endswith("; hotfix hf1 Rewards.Journeyman.rep: value now in waylay; move the path from set to affects")


def test_bad_builds_json_fails_the_check(env):
    report = env.check(Opener(bodies(env, builds=b"<html>")))
    assert report.code == 1
    assert report.lines[0].startswith("outdated: check failed: wago: ")


def test_no_forever_build_listed_fails_the_check(env):
    report = env.check(Opener(bodies(env, builds=builds_body("1.15.8.1"))))
    assert report.code == 1
    assert "no Forever build" in report.lines[0]


def test_get_sends_headers_and_returns_body():
    opener = Opener({"/x": b"body"})
    assert _get("https://h/x", opener, {"Accept": "a/b"}) == b"body"
    req, timeout = opener.calls[0]
    assert req.get_header("Accept") == "a/b"
    assert req.get_header("User-agent") == "gen_data.py/1 (python-urllib)"
    assert timeout == 60


def test_get_http_error_is_a_generror():
    with pytest.raises(GenError, match=r"^HTTP 403 https://h/x$"):
        _get("https://h/x", Opener(error=http_error(403)))


def test_cli_outdated_prints_lines_and_returns_the_code(env, monkeypatch, capsys):
    new = "1.60.1.71346"
    opener = Opener(bodies(env, builds=builds_body(new), tables={new: fixture_tables()}))
    monkeypatch.setattr(cli.urllib.request, "urlopen", opener)
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    rc = cli.main(["outdated", "--sources", str(env.sources), "--cache", str(env.cache), "--data", str(env.data),
                   "--hand", str(FIX / "hand_data.json"), "--hotfixes", str(FIX / "hotfixes.json")])
    assert rc == 4
    assert capsys.readouterr().out.strip() == (
        f"wago: new build {new} (pinned {PIN}): generated data unchanged; re-pin and list {PIN} under equivalent")


def test_cli_outdated_check_failure_is_code_1(env, monkeypatch, capsys):
    monkeypatch.setattr(cli.urllib.request, "urlopen", Opener(error=urllib.error.URLError("offline")))
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    rc = cli.main(["outdated", "--sources", str(env.sources), "--cache", str(env.cache), "--data", str(env.data),
                   "--hand", str(FIX / "hand_data.json"), "--hotfixes", str(FIX / "hotfixes.json")])
    assert rc == 1
    assert capsys.readouterr().out.startswith("outdated: check failed: ")


def test_a_non_numeric_wago_pin_fails_the_check(env):
    env.doc["sources"]["wago"]["ref"] = "1.60.1.fixture"
    env.sources.write_text(json.dumps(env.doc), encoding="utf-8")
    report = env.check(Opener(bodies(env)))
    assert report.code == 1
    assert report.lines[0] == "outdated: check failed: wago: pinned build 1.60.1.fixture is not a numeric version"
