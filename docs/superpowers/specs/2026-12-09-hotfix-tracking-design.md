# Hotfix tracking: design

Approved in conversation on 2026-12-09 ("build all three").

## Why

The WoW: Forever hotfixes of 2026-12-08 (notes posted 2026-12-09 01:09 UTC; client build 1.60.1.71346 appeared on wago.tools at 00:58 UTC) changed server-side writ values:

- Craftsman's Writs are one-time quests (were daily).
- Writ reputation: Journeyman 175, Expert 225, Artisan 300 (were 75 / 125 / 200).
- Writ gold: up to 1g / 2.5g / 6g (was up to 50s / 1g / 2g).
- Expert writs need level 20, Artisan writs level 35.
- New one-time quests: "You're Hired!" (after Shipping Label: 3 more stocked crates, gives 3000 rep, 25 Favor, a Sealed Journeyman Writ) and "Special Deliveries" (after You're Hired!: fulfil 3 writs, gives 4000 rep, 30 Favor, a choice of Sealed Writ).
- Filling crates with Wool, Silk, Mageweave or Runecloth, or Golden Power Cores, gave a lower-tier sealed crate than intended; fixed.

The new client build does not carry any of this: none of the DB2 rows we read changed. Our upstream sources (Waylay, Warlune) were not updated. Our in-game ingest only accepted records from the data's own build (71309), so every post-hotfix record was being ignored. Nothing in the project would have noticed.

Goal: a reliable way to notice such changes and adjust data and in-game checks, with three layers.

## Goals

1. **Hotfix log** (`tools/hotfixes.json`, hand-edited, dated, sourced). The generator applies its values on top of the sources. Ingest ignores in-game records older than the latest hotfix that touches the value they would measure.
2. **The game is the source of truth.** Every server-side value the hotfix touched and we hold in data is measured in game and corrected by ingest: writ rep per tier (Diplomat removed), pouch value (already row 9.11), the new one-time quests' rep and Favor.
3. **Early warning**: `py tools/gen_data.py outdated` reports a newer Forever client build (and whether it changes our generated data) and upstream files that changed. devwatch runs it at start and keeps going whatever it says.

Plus: adjust everything for the 2026-12-08 hotfix (first log entry, re-pin to 71346, docs and design for one-time writs).

## Non-goals

- Scraping Blizzard's news pages. The log is written by a person from the notes.
- Valuation (M3) code. The design doc is updated; the main addon does not read writ rewards yet.
- Measuring the level requirements or the one-time rule in game (stated by Blizzard; kept at L).

## Anti-goals

- Losing evidence from the user's run in progress that is still valid (crate Favor of unaffected crates, AH cuts, recipes, names...).
- A hotfix value silently beaten by a stale override, or silently kept after upstream catches up.
- devwatch refusing to start because a network check failed.

## Approaches considered

- **Upstream only** (wait for Waylay/Warlune, re-pin): rejected. They lag, and DB2 cannot show server-side rewards.
- **Hotfix values as Overrides**: rejected. Overrides cannot add fields or records, have no wildcards, and carry no date for ingest cut-offs.
- **Hotfix log as a privileged layer inside `compare.resolve` + per-path cut-offs in ingest + `outdated` command**: chosen.

## Design

### Hotfix log

`tools/hotfixes.json`:

```json
{
  "hotfixes": [
    {
      "id": "2026-12-08",
      "at": "2026-12-09T01:09:00Z",
      "source": "https://news.blizzard.com/en-us/article/24315281/wow-forever-hotfixes-december-8-2026",
      "notes": "...",
      "set": [
        {"path": "Rewards.Journeyman.rep", "was": "75", "value": 175, "confidence": "L"},
        {"path": "Rewards.Expert.minLevel", "value": 20, "confidence": "L"}
      ],
      "affects": ["Crates.248688.favor"]
    }
  ]
}
```

- `at` is an exact UTC instant, the latest time the change can have gone live (when the notes went up). A record with `t < at`, or no `t`, is pre-hotfix for every path the entry touches.
- `set` values are applied by the generator. `was` is optional: the Lua text every upstream source is expected to show. Paths use the Overrides path syntax and may be new fields, or new records in tables with no covering source (Rewards).
- `affects` lists further path patterns whose in-game evidence before `at` is void, without setting a value (`*` matches one dot-separated segment).
- A path is *touched* by an entry when it matches a `set` path or an `affects` pattern.

Generator, inside `resolve`, after merging sources and before applying overrides:

- A hotfixed path takes the hotfix value and its confidence label, and is never reported as a source mismatch. The observation map gains `hotfix = <value text>`, so an existing override on that path goes to REVIEW: a person (or ingest, re-measuring) must reconcile it.
- Upstream guard: when `was` is given and an upstream source shows the hotfix value, the build warns "hotfix value now in <source>; move the path from set to affects" (amended 2026-12-09: removing the entry would drop its cut-off and void ledger entries stored with its id, re-admitting pre-hotfix evidence; as an `affects` path it keeps both). When a source shows neither `was` nor the hotfix value, the build fails with a HOTFIX problem.
- The hotfix file is part of the stamp, Meta `sources`, and `verify`.

Writ rep per writ is derived from the tier: `Writs[*].rep = Rewards[tier].rep`. Adapters no longer provide `Writs.rep`. Waylay checks its per-writ rep equals its tier table. Warlune's rep-to-tier mapping also accepts the new values.

### Equivalent client builds

`sources.json` wago pin gains `"equivalent": ["1.60.1.71309"]`: older builds whose generated data is identical. Meta emits `equivalentBuilds`. Ingest accepts records from the data's build and from equivalent builds. Server-side changes are handled by the hotfix log, not by the build.

### Ingest cut-offs

- `Context` loads the hotfix log. `ctx.since(path) -> int | None` gives the latest `at` (epoch) of entries touching the path. `ctx.fresh(rec, path) -> bool` is false when the record is older (or has no `t`).
- Judges filter per path, not per row, since one window can feed several values:
  - 9.11: pouch openings by `Rewards.<tier>.pouchCopper` (the pouch-to-tier map keeps all writ events: pouch IDs did not change).
  - New writ-rep row: writ turn-ins by `Rewards.<tier>.rep`.
  - 9.7: fills of crates whose `Crates.<id>.favor` is touched (they may have given another sealed crate). Turn-ins are kept: a sealed crate gives its own Favor, and its group comes from the kept fills; a turn-in of a sealed crate seen only in cut-off fills is ignored. A touched crate's Favor is written only once it has been filled since the hotfix; other crates of its group are written from the group's turn-ins as before. (Amended 2026-12-09: the first implementation cut whole groups, losing evidence of unaffected crates.)
  - New one-time quest row: by the quest's Rewards paths.
- Rows say how many records they ignored and why, in evidence.
- Ledger: an entry in `applied.json` for a touched path written before the latest hotfix (entries record the hotfix id they were written under; entries without it count as written before any hotfix) no longer blocks a new measurement.

### In-game measurement

- `Writ` events carry Diplomat (known, rank), money, and allow a writ that pays money without a pouch (reported as a finding: pouch data would be obsolete).
- New row **9a-e Writ rep**: per tier, Diplomat removed with `_base_rep`; one turn-in per tier is enough (rep is fixed); disagreeing bases need you. Edits `Rewards.<tier>.rep` (C).
- New row **9a-f One-time quests**: the helper records quest titles in change windows. A window with one non-writ quest titled "You're Hired!" or "Special Deliveries" measures rep (Diplomat removed) and Favor into `Rewards.youreHired.*` / `Rewards.specialDeliveries.*`, and the quest ID. Excluded from sign-off (depends on the character's progress).
- Row 6 text: writs are one-time and level-gated (no "daily").

### `outdated`

`py tools/gen_data.py outdated [--sources --cache]`:

- wago: latest `wowf` build matching `^1\.60\.` from `https://wago.tools/api/builds` (robots.txt allows `/api/`). If newer than the pin, fetch its tables into the cache, build into a temporary folder, and compare generated files (ignoring stamp lines and Meta). Report "new build X: generated data unchanged; add the old build to equivalent and re-pin" or "... changes Recipes, Vendor; re-pin and review".
- github: latest commit of each pinned repo; when it differs from the pin, compare each pinned file's bytes at that commit with the pinned hash. Report changed files only.
- Exit codes: 0 up to date, 4 something to do, 1 the check failed. Network access goes through the injectable opener used by `fetch`.
- devwatch runs it once at start, shows the output (yellow plus a beep when it returns 4, a short note when it fails) and always goes on to ingest.

### The 2026-12-08 entry

- Set: `Rewards.<tier>.rep` 175 / 225 / 300 (L); `Rewards.<tier>.pouchCopper` scaled from the old means by the new caps, 6972 / 18773 / 45141 (U); `Rewards.Expert.minLevel` 20, `Rewards.Artisan.minLevel` 35 (L); `Rewards.writs.rule = "once"` (L); `Rewards.youreHired` {rep 3000, favor 25, crates 3, item 262888} (L); `Rewards.specialDeliveries` {rep 4000, favor 30, writs 3, choice {262888, 262889, 262890}} (L).
- Affects: `Crates.248688.favor`, `Crates.248693.favor`, `Crates.248698.favor`, `Crates.248707.favor` (bundles of the cloth and Golden Power Core fix).
- The stale override `Rewards.Artisan.pouchCopper = 15047` is removed.
- Re-pin wago to 1.60.1.71346 with 71309 as equivalent.

### Docs

`docs/design.md`, `docs/research/favor-system.md`, `docs/checklists/m1.md` (rows 2, 6, 9.11, 9a-a, new 9a-e and 9a-f, carried item 8 answered), README (outdated, hotfixes.json, the cut-off), and the checklist automation spec's record contract (quest titles).

## Left to the builder

Names of helpers and internal structure, test layout, exact wording of row texts and report lines, the temporary-folder handling in `outdated`.
