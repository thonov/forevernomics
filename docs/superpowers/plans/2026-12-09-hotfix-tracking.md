# Hotfix tracking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Notice game hotfixes reliably and adjust data and in-game checks: a dated hotfix log applied by the generator, per-value cut-offs and new measurements in ingest, and an `outdated` check run by devwatch.

**Architecture:** `tools/hotfixes.json` is loaded by a new `tools/gendata/hotfixes.py` and applied as a privileged layer inside `compare.resolve`. Ingest's `Context` gets the same log for per-path cut-offs, and accepts records from builds listed as equivalent in the wago pin. New M1 rows measure writ rep and the new one-time quests. A new `outdated` CLI command compares pins with upstream.

**Tech Stack:** Python 3.13 stdlib (pytest), Lua 5.1 (busted, luacheck), PowerShell (devwatch).

**Spec:** `docs/superpowers/specs/2026-12-09-hotfix-tracking-design.md`

## Global Constraints

- Python stays stdlib-only. Lua is 5.1. Game globals only in `dev/!ForevernomicsDev/API.lua` (helper) and `Core/API.lua` (main addon).
- Never run `ingest` or `devwatch.ps1` against the real repo; tests use temp dirs (`ingest_env`).
- Commit messages: conventional style; no Co-Authored-By trailer, no AI attribution. Do not push.
- Records saved before this change must keep working (additive record fields only; no `Store.SCHEMA` bump).
- Every item ID a player interacts with in a helper text is an `{item:id}` marker (enforced by an existing test).
- Full check (PowerShell): `$env:PATH = "C:\tools\lua51\bin;C:\tools\w64devkit\bin;$env:LOCALAPPDATA\Programs\luacheck;$env:PATH"; $env:NoDefaultCurrentDirectoryInExePath = $null; $env:PYTHONIOENCODING="utf-8"` then `py -m pytest tools -q`, `busted -o plainTerminal`, `luacheck .`, `py tools\check_toc.py`, `py tools\gen_data.py verify`. All must pass at the end of every task.
- Golden data: when the stamp inputs change, regenerate `tests/fixtures/data/*.lua` the way `tools/tests/test_build.py` documents (`REGEN`), and check `test_fixture_data_is_current` passes.
- Code map of the current code: `.superpowers/sdd/hotfix/map.md` (read the sections for the files you touch).

## Review Focus

1. A record with `t = nil`, or exactly at `at`, or from an equivalent build: cut-off and build rules must give the documented answer (nil = pre-hotfix; `t >= at` = fresh).
2. An existing Override on a hotfixed path: build must stop with REVIEW, not silently keep the override.
3. A writ window merged with a pouch opening or with a new-quest turn-in: must stay Mixed, never mis-measured.
4. `outdated` with no network, a 403/404, or GitHub rate-limit: exit 1 with a readable line; devwatch carries on to ingest.
5. Diplomat rank not read on a writ or quest window: unattributed, never a raw value written.

---

### Task 1: Hotfix log and generator layer

**Files:** create `tools/gendata/hotfixes.py`, `tools/tests/test_hotfixes.py` (do NOT create `tools/hotfixes.json` yet: an absent file keeps the real data stamp unchanged, and the real wago cache is not on this machine; Task 6 creates it), `tools/tests/fixtures/hotfixes.json` (`{"hotfixes": []}`); modify `tools/gendata/compare.py`, `tools/gendata/build.py`, `tools/gendata/cli.py`, `tools/gendata/ingest/run.py` (IngestPaths + build/verify calls), `tools/gendata/ingest/edits.py` (its `build_mod.build` call), `tools/gendata/adapters/waylay.py`, `tools/gendata/adapters/warlune.py`, tests that call `build`/`verify`, `tools/tests/conftest.py`, `tests/fixtures/data/*.lua` (regenerated).

**Interfaces (produces):**
- `HotfixSet(path: str, value: Any, confidence: str, was: str | None)`; `Hotfix(id: str, at: int, source: str, notes: str, set: tuple[HotfixSet, ...], affects: tuple[str, ...])`; `HotfixLog(entries: tuple[Hotfix, ...], text: str)`.
- `load_hotfixes(path) -> HotfixLog` (missing file = empty log, `text = ""`). Strict validation in the style of `adapters/hand.py`: duplicate keys, unknown keys, `id` unique non-empty, `at` ISO-8601 UTC `YYYY-MM-DDTHH:MM:SSZ` converted to epoch int, `source` non-empty, `set[].path` matching the Overrides path regex, `confidence` in C/L/U, `was` a string when given, `affects` patterns of dot segments where a segment may be `*`. Errors are `GenError("<file>: hotfixes[i].<field>: <problem>")`.
- `matches(pattern: str, path: str) -> bool` (`*` = exactly one segment).
- `HotfixLog.touching(path) -> list[Hotfix]`; `HotfixLog.since(path) -> int | None` (max `at`); `HotfixLog.latest_id(path) -> str | None`.
- `HotfixLog.values(table) -> dict[path, HotfixSet]` (the latest entry wins when two set the same path).
- `resolve(table, sources, overrides, conf_for=..., hotfixes: HotfixLog | None = None)`; new `Problem.kind` "HOTFIX"; `Resolved.warnings` gets "hotfix <id> <path>: value now in <source>; remove the entry".
- `build(..., hotfix_file: Path | None = None)`; `compute_stamp(..., hotfix_text: str = "")` adds `"hotfixes": sha256_text(hotfix_text)` only when `hotfix_text` is non-empty (keeps old stamps valid for no file); Meta `sources.hotfixes = _short(text)` when non-empty; `verify(data_dir, sources_file, hand_file, hotfix_file=None)`.
- CLI: `default_paths()["hotfixes"]`, `--hotfixes` on build, verify, ingest. `IngestPaths.hotfixes`.

- [ ] Step 1: tests in `test_hotfixes.py` for loading/validation (good file, each error), `matches`, `since`/`latest_id`/`values`.
- [ ] Step 2: tests in `test_compare.py`: hotfix value wins over two agreeing sources without MISMATCH; hotfix creates a new field and a new Rewards record; conf label from the entry; `was` guard (all sources == was: applied silently; a source == value: warning; other: HOTFIX problem); override on a hotfixed path gives REVIEW until its `seen` includes `hotfix`.
- [ ] Step 3: tests in `test_build.py`: stamp changes with a non-empty hotfix file and not with an absent one; Meta.sources.hotfixes; verify reports stale data when hotfixes.json changes; `Writs[*].rep` equals `Rewards[tier].rep`, including after a hotfix on `Rewards.<tier>.rep`.
- [ ] Step 4: implement. Writ rep: remove `"rep"` from `PROVIDES["Writs"]` in both adapters; Waylay raises `GenError` when a writ's rep differs from `writRepByTier[tier]`; Warlune's `TIER_BY_REP` also accepts 175/225/300; `build` derives `rep` into the resolved Writs records from the resolved Rewards before emission.
- [ ] Step 5: regenerate golden data; full check green.
- [ ] Step 6: commit `feat(gendata): hotfix log applied on top of sources; writ rep from tier`.

### Task 2: Equivalent client builds

**Files:** `tools/gendata/sources.py` (Pin gains `equivalent: tuple[str, ...] = ()`, read from the optional `equivalent` list), `tools/gendata/build.py` (Meta `equivalentBuilds` list, wago mode only, emitted only when non-empty; a non-empty list is hashed into the wago stamp entry by `compute_stamp`, so editing it makes `verify` report stale data; only a wago-db2 pin may carry the list), `tools/gendata/ingest/context.py` (`Context.builds: frozenset[str]` = clientBuild plus Meta.equivalentBuilds; `of()` keeps records whose build is in it; `foreign()` the rest with a build), tests in `test_sources.py`, `test_build.py`, `test_ingest_model.py`, `test_ingest_run.py`.

- [ ] Step 1: tests: pin with/without `equivalent`; Meta emits the list; `of()` accepts an equivalent build and `foreign()` excludes it; the run summary no longer reports equivalent records as foreign.
- [ ] Step 2: implement; `_version` row (m1.py) passes when the client build is the data build or an equivalent one, and the data tables equal the data build (test it).
- [ ] Step 3: full check; commit `feat(gendata): accept records from equivalent client builds`.

### Task 3: Ingest cut-offs

**Files:** `tools/gendata/ingest/context.py` (`Context.load(..., hotfix_file=None)`, field `hotfixes: HotfixLog`, `since(path)`, `fresh(rec, path) -> bool`: `t is not None and (since is None or t >= since)`), `tools/gendata/ingest/run.py` (pass the path), `tools/gendata/ingest/edits.py` (ledger entries store `"hotfix": ctx.hotfixes.latest_id(path)`; an existing entry whose stored hotfix id (missing = None) differs from the current `latest_id(path)` is ignored, as if absent), `tools/gendata/checks/m1.py` (9.11 openings filtered by `Rewards.<tier>.pouchCopper`; 9.7 fills and turn-ins dropped when any crate of their group has a touched `Crates.<id>.favor` and the record is not fresh for it), tests.

- [ ] Step 1: tests: `fresh` for nil `t`, `t < at`, `t == at`, untouched path; ledger entry written before a hotfix no longer conflicts and is rewritten with the id; 9.11 ignores a pre-hotfix opening and says so in evidence ("N openings before hotfix <id> ignored"); 9.7 ignores a pre-hotfix fill of an affected crate but keeps one of an unaffected crate.
- [ ] Step 2: implement; full check; commit `feat(ingest): ignore evidence older than the latest hotfix touching a value`.

### Task 4: Writ and one-time quest measurement

**Files:** `dev/!ForevernomicsDev/API.lua` (`API.QuestTitle(id)` via `C_QuestLog.GetTitleForQuestID`, guarded), `dev/!ForevernomicsDev/Recorders.lua` (change windows record `titles = {[questID] = title}` for turned-in quests when a title is known; quest records get `title`), `.luacheckrc`, `tests/helpers/fake_dev_api.lua`, `tests/dev/*_spec.lua`; `tools/gendata/ingest/changes.py` (`Writ` gains `money: int = 0`, `diplomat: bool = False`, `diplomat_rank: int | None = None`, and `pouch: int | None`: a writ with no pouch but money > 0 classifies; new `QuestReward(quest: int, title: str | None, rep: int, favor: int, diplomat: bool, diplomat_rank: int | None)` for a window with exactly one turned-in quest that is not a writ quest, no watched item changes except Sealed Writs, and rep > 0); `Window.titles`; `tools/gendata/checks/m1.py` (rows 9a-e "Writ rep" and 9a-f "One-time quests" after 9a-d; row 6 text "one-time, already done, or level 20/35" instead of "daily"; 9a-a reports writs that paid money without a pouch as a finding and needs you; `_mixed_rows` routes writ windows to 9a-e too; `finish` excludes 9a-f from sign-off); `docs/checklists/m1.md` (rows 9a-e, 9a-f in the second E table with expected values; row 6 expected text); tests.

Row 9a-e: per tier from `Writs[ev.writ].tier`, only events fresh for `Rewards.<tier>.rep`; Diplomat as in `_receipt` (`_base_rep`; rank unread but Diplomat known: unattributed; no fit: unattributed); one or more agreeing bases → pass, `Measured("Rewards.<tier>.rep", base, "measured in game <build>: <n> writs gave <base> rep[ after removing Diplomat]")`; disagreeing → needs you. Text: "Turn in writs of each tier you can, one at a time, at least 3 seconds apart".

Row 9a-f: `QuestReward` events whose title is "You're Hired!" (key `youreHired`) or "Special Deliveries" (key `specialDeliveries`), fresh for `Rewards.<key>.rep`; Diplomat removed as above; edits `Rewards.<key>.rep`, `Rewards.<key>.favor`, `Rewards.<key>.quest` (C). Not seen: open. Text names both quests.

- [ ] Step 1: busted specs for titles in change and quest records (title unknown → no entry).
- [ ] Step 2: pytest for classification (writ with Diplomat fields, money-only writ, QuestReward, quest window with a crate item → not QuestReward), rows 9a-e/9a-f (pass, Diplomat removal, unread rank, disagreement, pre-hotfix ignored), row order test updated, row 6 text.
- [ ] Step 3: implement; full check; commit `feat(m1): measure writ rep per tier and the one-time quest rewards`.

### Task 5: `outdated` command and devwatch

**Files:** `tools/gendata/outdated.py`, `tools/gendata/sources.py` (split a generic `_get(url, opener, headers=None) -> bytes` out of `_download`), `tools/gendata/cli.py` (`outdated` subcommand with `--sources --cache --data --hand --hotfixes`), `tools/devwatch.ps1`, `README.md`, `tools/tests/test_outdated.py`.

- `check(pins_doc, pins, *, cache, data_dir, hand_file, hotfix_file, opener, sleep, clock) -> Report` where `Report(lines: list[str], code: int)`.
- wago: `https://wago.tools/api/builds`, entries of key `wowf`, versions matching `^1\.60\.`, compare numerically with the pin. For a newer build: download its pinned tables into `cache/wago/<new>/` (same spacing as `fetch`), run `build` into a temp dir with a temp sources.json whose wago ref is the new build and whose hashes are filled, compare every generated file except Meta with the current `Data/` ignoring `-- Stamp:` lines. Lines: "wago: new build <v> (pinned <p>): generated data unchanged; re-pin and list <p> under equivalent" or "wago: new build <v>: changes <files>; re-pin, rebuild and review".
- github: `https://api.github.com/repos/<repo>/commits/HEAD` with `Accept: application/vnd.github+json`; if the sha differs from the pin, fetch each pinned file from raw.githubusercontent at that sha and compare `_sha_bytes` with the pin. Lines only for changed files: "<name>: <file> changed upstream (pinned <ref8>, now <sha8>)".
- Code 0 "up to date" line, 4 when anything is listed, 1 on any GenError (line "outdated: check failed: <msg>").
- devwatch: after `-Install`, before the first ingest, run `outdated` inside try/catch; code 4: yellow text and one 660 Hz beep; code 1: a grey note; always continue. `-Once` runs it too.
- README: dev commands list, the robots.txt note (/api/ allowed), hotfixes.json as a hand-edited input, the cut-off rule, and what to do with an `outdated` report.

- [ ] Step 1: tests with the fake opener from `test_sources.py`: up to date; newer build with identical generated data (use the fixture cache: copy `1.60.1.fixture` tables as the new build); newer build with a changed table; non-Forever builds ignored; github sha moved with same files (no line) and changed file (line); HTTP error → code 1.
- [ ] Step 2: implement; full check; commit `feat(gendata): outdated command, run by devwatch at start`.

### Task 6: The 2026-12-08 hotfix, re-pin and docs

**Files:** `tools/hotfixes.json`, `Data/Overrides.lua` (remove `Rewards.Artisan.pouchCopper`), `tools/hand_data.json` (confidence patterns if needed), `tools/sources.json` (wago ref `1.60.1.71346`, `equivalent: ["1.60.1.71309"]`, hashes of 71346), `Data/*.lua` (rebuilt), `docs/design.md`, `docs/research/favor-system.md`, `docs/checklists/m1.md`, `docs/superpowers/specs/2026-12-03-checklist-automation-design.md`.

- [ ] Step 1: write the entry exactly as the spec's "The 2026-12-08 entry" section (id "2026-12-08", at "2026-12-09T01:09:00Z", source = the Blizzard URL, `was` for the three rep values "75"/"125"/"200" and the three pouchCopper values as Waylay shows them; Artisan pouchCopper `was` "15047").
- [ ] Step 2: re-pin: set ref and blank the five hashes, `py tools\gen_data.py fetch --update-pins`, confirm with `py tools\gen_data.py outdated` that 71346 matches, then `build` and `verify`. Check the diff of Data: only the hotfix values, Meta and stamps change.
- [ ] Step 3: docs per the spec's Docs section and the passage lists in `.superpowers/sdd/hotfix/map.md` ("tooling" section 7 and "m1" section 7). m1.md: rows 2 (71346), 6, 9.11 (new caps, mean is L, pouches opened before the hotfix are ignored), 9a-a (one-time), 9a-e, 9a-f, carried item 8 answered (Findings, source hotfix 2026-12-08), a short note on `tools/hotfixes.json` and the cut-off. That note must say that removing an entry (the "remove the entry" warning once upstream catches up) re-admits evidence older than it: ledger entries stored with its id are voided, and records before it count again for its paths.
- [ ] Step 4: full check; commit `feat(data): apply the 2026-12-08 hotfix and re-pin to 1.60.1.71346`.
