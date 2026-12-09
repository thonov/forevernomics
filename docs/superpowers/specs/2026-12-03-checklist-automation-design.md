# In-game checklist automation — Design

Status: draft for approval (2026-12-03). Builds on `feature/m1-data` before M1 Task 12 Steps 2–3.

## 1. Intent

The M1 in-game checklist (`docs/checklists/m1.md`) is accurate but tedious. Each row has the developer type a command or a
`/dump`, read a value off the screen, compare it with a table by eye, copy `FN` lines out of a SavedVariables file, and
then hand-write the data change: an `Overrides.lua` entry with an escaped `seen` table, a `"C"` key in
`tools/hand_data.json`, and the Result cell. Most of that is mechanical, and a slip in it ships wrong data.

The developer wants to spend game time only on what needs a person in the game: walking to a place, turning something in,
trying a bundle. Everything that can be read, compared, written down or edited should happen on its own. Later milestone
checklists (M2+) should reuse the same machinery.

The developer chose this shape (option 1 of two):

- **Record in the game, judge outside it.** A small developer-only helper addon records raw observations and Lua errors
  and runs the real addon's commands. A PowerShell watcher outside the game notices each `/reload` (the moment the game
  writes SavedVariables) and runs a Python `ingest` command. `ingest` compares what was recorded with the data, writes the
  data edits into the working copy, rebuilds, and prints what passed, what differed and what is still open.

## 2. Goals, non-goals, anti-goals

Goals:

- No typed `/fn` or `/dump` commands during a checklist run; each row is a button or happens by itself.
- No reading values off the screen and comparing them by eye.
- No copying from SavedVariables files; no hand-written overrides, `seen` tables, `"C"` keys or Result cells.
- Any Lua error from Forevernomics or the helper is captured with its stack and shown in a copy box (select-all, Ctrl+C),
  and the watcher prints it too.
- Feedback within a few seconds of each `/reload`.
- Reusable: a milestone's checks are a data file; M2+ add their own.

Non-goals:

- Automating physical play (moving, trading, turning in). The developer still does those.
- Committing. `ingest` edits the working copy; the developer reviews with `git diff`; commits happen as today.
- Network access of any kind.
- Shipping the helper to players. It is a developer tool and stays out of release packages (M6 packaging must exclude it).
- Testing the other faction. The developer has one character, so faction checks cover that character's faction only.

Anti-goals (would make this a failure even if it works):

- `ingest` writing a value it cannot attribute with certainty. An ambiguous observation goes in the report as
  "unattributed", never into data.
- Noisy or surprising edits: whole-file rewrites of `tools/hand_data.json` or `Data/Overrides.lua`, edits to generated
  `Data/*.lua` files, or edits that change on every run. `ingest` is idempotent: the same recordings give no new changes.
- The helper changing how Forevernomics behaves when both are loaded (errors, taint, swallowed errors).
- Comparison rules in two places. Lua records; only Python judges.

## 3. Constraints

- Game: WoW: Forever client, interface 16001, Lua 5.1 addon environment. APIs must be checked against
  `Gethe/wow-ui-source@forever` (the scout the project already uses); `docs/research/favor-system.md` lists confirmed ones
  (for example the `C_TradeSkillUI` pattern and its `[U]` `GetAllRecipeIDs`).
- An addon cannot write files or set the clipboard. It can only save its SavedVariables, which the game writes at
  `/reload`, logout or exit. Copying is "text pre-selected in an edit box, press Ctrl+C".
- The main addon's namespace is private (`local _, ns = ...`). The helper reaches it only through public surfaces:
  `SlashCmdList.FOREVERNOMICS`, the `ForevernomicsChar.probeLog` saved table and chat output. The shipped addon gets no
  new hooks for the helper.
- Project rules carry over: Python under `tools/` is standard library only and tested by pytest in CI (Ubuntu); Lua is 5.1,
  luacheck-clean and busted-tested with a fake game API; only one boundary file per addon touches game globals.
- The developer runs PowerShell on Windows. The watcher must run on Windows PowerShell 5.1 and PowerShell 7.
- The game runs on a different PC from the development machine. Everything in this design runs on the **gaming PC**, from
  its own clone of the repo on `feature/m1-data`: git and Python 3.13 are installed there, and both addons are junctioned
  from that clone (README `New-Item -ItemType Junction`). `ingest`'s edits land in that clone's working copy; the
  developer reviews them there and commits and pushes from there (identity and message rules as in the rest of the
  project). One-time setup on that PC: clone, check out the branch, `py tools\gen_data.py fetch` (fills the git-ignored
  `tools\.cache` with the pinned sources that `build` checks offline), then `tools\devwatch.ps1 -Install`. Lua tooling
  (busted, luacheck) is not needed on the gaming PC; CI runs it on push.
- The game only scans top-level AddOns folders, so a nested `dev/` folder inside the repo is invisible to it unless
  junctioned separately.

## 4. Approaches considered

1. **Record in the game, judge outside (chosen).** Helper records raw facts; watcher + Python `ingest` judge, edit and
   rebuild. Every rule lives once, in tested Python next to the generator that already reads `Data/*.lua`,
   `Overrides.lua` and `hand_data.json`. Cost: results appear after a `/reload`, not instantly.
2. **Judge in the game too.** The helper would compare against the data tables live. Rejected: the shipped addon would
   have to expose its tables to the helper, and every rule would exist in Lua and Python and drift.

A watcher-less variant (run `ingest` by hand after each `/reload`) was dropped: it keeps a manual step the developer
asked to remove. The watcher still has a `-Once` switch for that use.

## 5. Design

### 5.1 Pieces and data flow

```
in game                                   outside the game (gaming PC, its repo clone)  
-------                                   ----------------------------------------------
ForevernomicsDev (helper addon)           tools/devwatch.ps1 (watcher)
  /fnd panel: rows, buttons, copy box       watches WTF\Account\...\SavedVariables
  recorders: money, Favor, rep, bags,       on change (debounced): py tools\gen_data.py ingest
    quests, AH, mail invoices, merchant,  tools/gendata/ingest (Python)
    profession windows                      reads ForevernomicsDev.lua + Forevernomics.lua (probeLog)
  error capture                             judges each checklist row
  runs /fn commands via SlashCmdList        edits Overrides.lua / hand_data.json / docs/checklists/m1.md
        |                                   runs build + verify, prints the report
        |  /reload writes SavedVariables    writes dev/ForevernomicsDev/Checklist.lua (rows + status)
        +---------------------------------->        |
        <-------------------------------------------+  next /reload: panel shows row status
```

### 5.2 Helper addon `ForevernomicsDev`

Location: `dev/!ForevernomicsDev/` in the repo, junctioned to `Interface\AddOns\!ForevernomicsDev` (the watcher's
`-Install` switch creates the junction after confirming the path; README documents it). The `!` prefix makes the client
load it before Forevernomics, so its error capture is in place before Forevernomics' files and `ADDON_LOADED` run
(the convention error-catching addons use). It therefore declares no `## Dependencies`; it looks up
`SlashCmdList.FOREVERNOMICS` and `ForevernomicsChar` only when it needs them, and says so if Forevernomics is not loaded.

- **toc:** `!ForevernomicsDev.toc`, interface 16001, `## SavedVariables: ForevernomicsDevDB` (account-wide; every
  record carries character, realm, faction and client build). Files: an `API.lua` boundary (the only file touching game
  globals), the recorders, the panel, and `Checklist.lua` last.
- **`Checklist.lua` is generated by `ingest`, never hand-written, and git-ignored.** It holds the current milestone's rows:
  id, short label, one-line instruction, the row's action (below) and its last status from `ingest`
  (`pass` / `differs` / `open` / `unattributed` / `needs you`, with a short note). The helper knows nothing about a
  milestone by itself; it renders this file. The watcher writes it once at start, so the first load already has rows.
  Status lags by one `/reload` (the game reads addon files only at load); the watcher's terminal is the live view.
- **Row actions** (data in `Checklist.lua`):
  - `slash`: run a Forevernomics command through `SlashCmdList.FOREVERNOMICS("<args>")`, capture what it prints to chat
    while it runs, and save the lines as a record.
  - `read`: the helper reads named values itself and records them (the `/dump` rows: currency 3402's name, faction 2586 /
    2587 names).
  - `answer`: buttons with fixed choices for what only the developer can see (for example the ore fill test: "only 11370",
    "11099 too", "only 11099"; per writ: "can accept" / "cannot accept"). A click saves an answer record.
  - `passive`: nothing to press; a recorder covers it (shown as "do X; recorded automatically").
- **Recorders** (always on while the helper is loaded; each appends a raw record, capped ring buffer):
  - *Changes (turn-ins, openings, purchases):* snapshot money, Favor (currency 3402), reputation and standing of
    2586/2587, and counts of watched items (the watch list comes from `Checklist.lua`: empty and sealed crates, Coin
    Pouches, receipt 262902 and its container 262917, Shipping Label 280179). On any change to those, write one record of
    everything that changed within a short window, with the quest ID if a quest was turned in, whether a merchant was
    open, whether Diplomat (spell 1225485) is known, and the Legacy talent ranks of Diplomat and Performance Bonus
    (spell 1225456) read from the Legacy talent trees (`talents`, added 2026-12-08), and the title of each turned-in
    quest whose title is known (`titles = {[questID] = title}`, added 2026-12-09 for the one-time quests of the
    2026-12-08 hotfix; no entry when the title is unknown). Attribution is `ingest`'s job.
  - *Auction House:* on open, record map ID, zone and subzone texts and faction, then run `/fn probe ah` automatically
    (its `P04` lands in `probeLog` as today).
  - *Auction listings:* when the developer posts an auction, record item, quantity, price and the AH's map ID, so a
    later invoice can be tied to the house it sold at.
  - *Mail invoices:* when the inbox updates, record each auction invoice (type, item, sale price, deposit, cut) with the
    sender.
  - *Merchant:* on open, record each item's ID, price and stack size.
  - *Profession windows:* on open/update, record every visible recipe: spell or recipe ID, output item, yield min/max,
    reagents with quantities.
  - *Quests:* record accepted quest IDs (with `title` when known, added 2026-12-09) and writ items in bags, as
    supporting evidence for writ answers.
- **Error capture:** chain the game error handler (keep and call the previous one; never swallow). Each error is saved
  with stack, addon version, client build and time. The panel shows a count of new errors and opens the copy box on click.
- **Copy box:** a scrolling multi-line edit box with the text selected. Sources: the last command's output, new errors,
  or a session summary (everything recorded since login). Used for pasting into chat with Claude, not for the checklist.
- **Commands:** `/fnd` toggles the panel; `/fnd copy` opens the copy box with the session summary.

### 5.3 Watcher `tools/devwatch.ps1`

Thin: no parsing, no rules.

- `-Game <Forever client folder>` the first time; remembered in a git-ignored `tools/.local/devwatch.json`.
- On start: runs `py tools\gen_data.py outdated` once (added 2026-12-09: a newer Forever build or changed upstream
  files show in yellow with one beep, a failed check as a short note; it always goes on), then `ingest` once (this also
  writes `Checklist.lua`), then watches `WTF\Account\` recursively for
  `Forevernomics.lua` and `!ForevernomicsDev.lua`, debounced (the game writes several files per `/reload`), and runs
  `py tools\gen_data.py ingest --wtf <WTF folder> --milestone m1` on each change.
- Prints `ingest`'s report; beeps on a new Lua error or a build/verify failure.
- `-Once` runs a single ingest and exits. `-Install` creates the helper junction after confirming.

### 5.4 `gen_data.py ingest` (Python, stdlib, in `tools/gendata/`)

1. **Read** the helper's account file and each character's `Forevernomics.lua` (`probeLog`). The game's SavedVariables
   format is top-level `Name = { ... }` assignments; extend `luaread` to read it (same restricted, never-executed reader).
   New records (by a stable record id) are appended to an evidence archive, `tools/.cache/devwatch/evidence.json`
   (git-ignored), so evidence survives the helper's capped buffer and `probeLog`'s 20 runs. `ingest` judges from the
   archive, never from only what is still in the game files.
2. **Judge** each row of the milestone's check definition (`tools/gendata/checks/m1.py`, section 5.5) from the
   recordings and the current data (generated `Data/*.lua`, `Overrides.lua`, `hand_data.json`), giving `pass`,
   `differs`, `open`, `unattributed` or `needs you` (a case the rules don't cover; the report says what to do by hand).
3. **Edit** for `pass` and `differs`, using the rules m1.md spells out today:
   - confirmed and unchanged → exact `"C"` key in `hand_data.json` `confidence` (or `confidence = "C"` + reason on an
     existing override), and the run noted in the section's `source` text;
   - differs → corrected hand data for hand-data fields, otherwise an `Overrides.lua` entry with `seen` filled in from the
     current sources automatically (the generator already computes these as `REVIEW ... now` pairs and stubs);
   - the Result cell and the pasted-lines blocks in `docs/checklists/m1.md`, and "Findings" / "Carried-over" lists.
   Edits are surgical: `Overrides.lua` one line per entry in its existing style; `hand_data.json` re-serialised byte-
   identically to its current layout (indent 2, ASCII escapes) so a diff shows only the change.
4. **Rebuild and verify** (`build`, then `verify`), as the developer does by hand today.
5. **Report** to the terminal and `tools/.cache/devwatch/last-report.txt`: one line per row (status, row, what was seen),
   new Lua errors with their first stack line, the files changed, build/verify result. Then write `Checklist.lua`.

Rules: idempotent; never touches generated `Data/*.lua` except through `build`; records from a client build other than
`Meta.clientBuild` or one of `Meta.equivalentBuilds` (added 2026-12-09) are reported, not applied; a record older than
the latest `tools/hotfixes.json` entry touching the value it would measure (or with no time) is ignored for that value,
and the row says how many it ignored; a measurement that varies (pouches) follows m1.md's rule (C if every
opening gave the same amount, else the mean with L and the range in the reason). `ingest` never reverts or silently
revises an edit it made: when later evidence contradicts it, the row becomes `needs you` with both observations. The
m1.md evidence blocks (the old "paste here" blocks) are generated from the archive, so the committed checklist carries the
evidence.

### 5.5 M1 rows: what the developer does, what records it, what `ingest` does

| Row | Developer in game | Recorded by | `ingest` |
|---|---|---|---|
| 1 load | `/reload` with the helper loaded | error capture | pass if no Forevernomics error since load |
| 2 version | press Run (`/fn version`) | `slash` capture | compare build with `Meta.clientBuild` |
| 3 ore names | press Run (`/fn probe`) | `probeLog` P09 | compare names and tooltip with M0's |
| 4 ore fill | do the fill test, click the outcome | `answer` | apply the outcome edit to `Crates.248697.options` (an "only 11099" answer is `needs you`, as m1.md says) |
| 5a–c neutral AH | open each neutral AH | AH recorder + `probeLog` P04 | compare map, zone and subzone with `ahZones` and correct them if they differ. The **house** is confirmed only when a sale listed at that AH shows the Neutral cut (row 9.3); a location alone does not prove the house, so without a sale it stays `U` and is reported |
| 6 writs | try each of the four writs, click can/cannot accept | `answer` + quest recorder | **report only, no data edits**: one faction can show "my faction can accept", never "the other cannot"; a writ listed for the other faction that this character can accept is flagged `needs you`. Everything goes to Carried-over |
| 7 recipes | open each profession window | profession recorder | compare every recorded recipe whose output is in the emitted `Data/Recipes.lua` (the tracked closure), not just two; override per difference. A recorded recipe whose output is a tracked item but that `Recipes.lua` lacks goes to Carried-over "Discovery"; all other recipes are only counted in the report |
| 8 vial | open a vendor selling 3372 | merchant recorder | price / stack vs `Vendor[3372].price` |
| 9.3 AH cut | list one item at each house; open the mailbox when the sale mail arrives | listing + invoice recorders | invoice tied to its listing's house; rate = cut / price per house → `fees` |
| 9.7 crates | turn in crates | change recorder | a sealed crate (and its turn-in quest) is the same for every crate of one tier and colour, so a turn-in measures the whole group (for example 248690–248694) and writes all its `Crates.<id>.favor` overrides. Because a Performance Bonus can double a turn-in's Favor at random, `C` needs two turn-ins in a group that agree; a single turn-in, or one exactly double another, is reported, not applied. Groups with no `Crates` entry are reported in Findings. Silver → `perFavor` from agreeing turn-ins |
| 9.11 pouches | open pouches | change recorder | money per tier → `Rewards.<tier>.pouchCopper`; openings before the latest hotfix touching it are ignored |
| 9a-a pouch IDs | (same openings) | change recorder | item ID per tier → `pouchItem` |
| 9a-b receipt | buy receipt 262902, use it, turn in the result | change recorder | the Favor drop with 262902 appearing at a merchant → `favor`; the rep from the 262917 turn-in → `rep`; `minStanding` is never confirmed automatically (buying above Friendly cannot prove the minimum) and is reported |
| 9a-c first crate | nothing: the developer's only character has already turned in a crate | — | not built; the row is `not yet` and carried over (the first-crate bonus comes as Shipping Label 280179 and needs a fresh character) |
| 9a-d names | press Read | `read` | names of currency 3402 and the character's own faction |
| 9a-e writ rep (added 2026-12-09) | turn in writs, one at a time | change recorder | rep per tier, Diplomat worked back (rank unread: unattributed) → `Rewards.<tier>.rep`; turn-ins before the latest hotfix touching it are ignored |
| 9a-f one-time quests (added 2026-12-09) | turn in "You're Hired!" and "Special Deliveries" | change recorder (quest titles) | rep (Diplomat worked back) and Favor → `Rewards.youreHired.*` / `Rewards.specialDeliveries.*`; the quest ID is reported in the row's note and evidence, and written to data only once a layer (for example a hotfix `set` of `Rewards.<key>.quest`) provides that field; not part of the sign-off |
| 10 sign-off | nothing | — | fills Findings and Carried-over; the developer reviews the diff |

### 5.6 Checklist document

`docs/checklists/m1.md` keeps its tables, Findings and Carried-over lists as the record of the run. Its how-to prose (the
correction paths, "How to fill `seen`") is replaced by a short "How to run" (start the watcher, `/fnd`, `/reload` after
each chunk of play, review `git diff`), because `ingest` now does those edits. Row 6 and the first-crate row are reworded
for one character.

## 6. Testing

- Python: pytest for the SavedVariables reader (fixtures in the exact format the game writes, including `-- [n]` index
  comments and escaped strings), every row's judging and edit rule, idempotency, byte-stable `hand_data.json` and
  `Overrides.lua` edits, and the report. Runs in CI like the rest of `tools/`.
- Lua: busted specs for the helper with a fake game API: recorder event sequences → records, answer and slash actions,
  error-handler chaining, ring-buffer caps, rendering a `Checklist.lua`. luacheck covers `dev/`.
- PowerShell: no logic to test; a manual smoke run (`-Once`) is part of the build's own checklist.

## 7. Decided by the developer

- Option 1 (record in game, judge outside); a PowerShell watcher plus a small helper addon that runs the real addon's
  commands and gives copy-and-paste output for errors.
- Only one character, one faction: no cross-faction tests. That character has already turned in a crate, so the
  first-crate bonus is not measured.
- The game runs on another PC; the repo is cloned there (git + Python 3.13) and the whole loop runs on that PC.

## 8. Calls made in this design (open to correction)

- Built on `feature/m1-data` before the M1 checklist run, so the M1 PR grows.
- Helper lives in `dev/!ForevernomicsDev/` and loads before Forevernomics to catch load-time errors; account-wide
  SavedVariables; developer-only, excluded from packaging.
- Evidence is archived outside the game files (git-ignored) and summarised into the committed m1.md; `ingest` never
  reverts its own edits.
- One-faction writ answers never change data (row 6); a neutral house is confirmed only through a measured Neutral cut.
- Crate Favor is measured per tier-and-colour group and needs two agreeing turn-ins for `C`.
- Row 7 compares only recipes in the emitted closure.
- `ingest` writes edits into the working copy for review; it never commits.
- The panel's rows come from `Checklist.lua` written by `ingest`, so Python owns the row list; status lags one `/reload`.
- The checklist's manual procedures are removed from m1.md rather than kept as a fallback; `needs you` cases print the
  exact edit to make by hand.

## 9. Left to the builder

- Exact event names and API calls, verified against `wow-ui-source@forever` (with `[U]` APIs guarded).
- Panel look and layout, window size, fonts.
- The turn-in recorder's change window length and the attribution rules' details, as long as ambiguity is reported, not
  applied.
- Record and error caps, the `Checklist.lua` schema, report wording.
