# Forevernomics — Design

Status: approved in brainstorming, 2026-11-30; revised after an independent review the same day. Licence: MIT.

Forevernomics is an addon for **World of Warcraft: Forever** that helps players navigate the economy for old and new items. Version 1 focuses on the Merchant's Favor trade system: it scans the Auction House for **Waylaid Crates**, **Craftsman's Writs** and everything needed to complete them, prices each item as the cheaper of buying or crafting it, and ranks crates by **gold per Merchant's Favor** and writs by **gold per reputation point**, for both buyers and sellers.

More than 30 crate/writ tools appeared within weeks of Forever's launch. Forevernomics is set apart by:

1. **A general market core**: crates and writs are the first module on top of an item-agnostic price store that any item can be pinned to.
2. **A real seller view**: what to list, and when to sell rather than complete.

Research behind this design, with sources: [`research/favor-system.md`](research/favor-system.md) (client API, crate/writ data, economy mechanics, existing addons) and [`research/addon-comms.md`](research/addon-comms.md) (sharing prices between players). Confidence labels used here and there: **[C]** confirmed, **[L]** likely, **[U]** uncertain. Anything marked [L] or [U] is data-driven and overridable, and appears in the in-game checklist (§7).

---

## 0. Decisions

| Topic | Decision |
|---|---|
| Core job (v1) | AH scanning for crates, writs and everything needed to fill/fulfil them |
| Audience | Buyers (cheapest progress) and sellers (what to list) |
| Fill-item cost | min(buy on AH, craft from AH-bought materials) |
| Reward valuation | Gold per Favor (crates) and gold per reputation point (writs), no conversion to one gold value. The one exception, approved with §4: the Forged Delivery Receipt row, which values Favor at the day's best crate rate and is labelled as an estimate |
| Approach | Shipped, generated data tables + targeted AH searches. Learning not-yet-seen items in game is a later feature (Discovery module) |
| Scan scope | Tracked items only (crates, writs, their fill and hand-in items, materials, pinned items); no all-items scan |
| History | 7 days, every scan, tracked items only |
| House | Detected from the zone when the AH opens |
| UI | AH tab **and** a standalone window |
| v1 extras | Tooltip info, shopping list, deal alerts, price history |
| Positioning | General market core + Favor module |
| Other addons | Standalone; Auctionator/TSM prices used when installed |
| Recipe data | wago.tools DB2 exports of the Forever client (pinned build), cross-checked with Warlune's `recipes.json` (MIT); in-game profession windows override it. Wowhead is not used: its terms forbid automated access (checked 2026-11-30) |
| Libraries | None (plain Blizzard templates) |
| Licence | MIT; reuse MIT data with credit; no GPL or all-rights-reserved code |

---

## 1. Platform facts

- Forever runs on the **modern (Mainline-family) client**: `## Interface: 16001`, `WOW_PROJECT_ID == 18` (`WOW_PROJECT_CAMELOT`), client 1.60.x. Blizzard UI source: `Gethe/wow-ui-source`, branch `forever`. [C]
- Auction House API is modern **`C_AuctionHouse`** only; the legacy `QueryAuctionItems` path does not exist. [C]
- **No realms.** Each ruleset (PvP, Normal, RP, RP-PvP) has three AH houses: **Alliance, Horde, Neutral**. [C] `GetRealmName()` can be blank. [L]
- **Posting, buying and cancelling** need a hardware event (a click). [C] Searches are not listed as needing one; existing Forever addons run search queues automatically [L]. To confirm in game (§7, item 1).
- Addons cannot make network calls; data persists only through SavedVariables. [C]
- SavedVariables can come back nil on a cold start. [L] 12.x-style "secret values" exist, e.g. in tooltips during combat. [C]
- Crates and their fill materials are AH commodities. [L] Whether writs and Sealed Writs are commodities is unknown [U]; many writ hand-in items are crafted gear, which are item auctions.
- Search throttle is roughly 100 searches/minute. [U] The full-scan (`ReplicateItems`) cooldown is about 15 minutes per account. [L]
- AH cut and deposit rates per house are not in the research [U]. Classic used 5% at faction houses and 15% at neutral ones; v1 ships those cut rates as defaults in data and checks them in game. Deposits are not shipped: the game computes them (`C_AuctionHouse.CalculateCommodityDeposit` / `CalculateItemDeposit`).

---

## 2. Architecture

Each layer talks only to the one below it.

```
UI           AH tab · standalone window · tooltips · deal alerts · settings
Modules      Favor module (crates, writs, Sealed Writs, receipts, shopping list, alerts, turn-in corrections)
Valuation    totalCost(item, n) = min(buy n on AH, craft n from materials)
             gold per Favor · gold per rep · seller margins
Market core  price store + 7-day history, keyed by {region, ruleset, house, itemID}
Providers    own search scans · Auctionator · TSM · vendor
Data         generated Lua tables: crates, writs, rewards, recipes, tracked set, vendor prices,
             AH zones, fees, overrides
```

### Providers and precedence

A provider answers "price for item X at house H" with a source, an age, and (if it has one) listing depth.

1. **Own scan with depth** wins whenever its depth is younger than the freshness limit (default 3 hours, judged on `depthT`).
2. Otherwise the freshest of **own scan (min only), Auctionator, TSM**. Min-only prices cost N units as `min × N` and mark the row lower-confidence.
3. **Vendor**: for items a merchant sells (thread, flux, vials; `Data/Vendor.lua`), the buy cost is the cheaper of the vendor price (unlimited supply) and the AH price from rules 1–2. Vendor prices are not used for any other item.

### Other layers

- **Market core** is item-agnostic. Anything pinned joins the tracked set.
- **Valuation** is pure Lua: no UI and no game API calls, so it is unit-tested outside the game.
- **Favor module** builds the Buy/Sell rankings, shopping lists and alert rules. It also records actual Favor, reputation and money received at turn-ins, which **only corrects values of crates and writs already in the tables**. Learning items the tables don't know is the later Discovery module.
- **Data** is generated by `tools/gen_data.py` and checked in.

### Repo layout

```
Forevernomics.toc          Interface 16001, SavedVariables: ForevernomicsDB,
                           SavedVariablesPerCharacter: ForevernomicsChar
Core/        init, DB load checks, events, slash commands, API.lua (wrapper over game APIs)
Data/        GENERATED: Meta (version stamp), Crates, Writs, Rewards, Recipes, Tracked, Vendor, AHZones, Fees
             HAND-EDITED: Overrides.lua (settled conflicts, each with reason and confidence)
Providers/   Search (own scans), Auctionator, TSM, Vendor
Market/      price store, history, freshness
Valuation/   totalCost (buy or craft), Favor and reputation costs, seller margins
Modules/Favor/  rankings, shopping list, deal alerts, turn-in corrections
UI/          AHTab, Window, Tooltip, Alerts, Settings
tools/       gen_data.py and its source adapters; HAND-EDITED hand_data.json (inputs no source
             provides: AH zones, fee cuts, reward IDs, faction writs, vendor list, excluded spells,
             confidence labels)
tests/       busted specs + WoW API stubs
docs/        this design + research
LICENSE (MIT), CREDITS.md
```

---

## 3. Scanning and price storage

### Tracked set

Generated in M1 as `Data/Tracked.lua`: the union of

- 30 crates, 150 writs, 3 Sealed Writs;
- every crate bundle item (96) and every writ hand-in item (~150);
- the recursive materials (up to 4 levels) of every craftable fill or hand-in item, excluding the five leather trade-up recipes (spells 2881, 20648, 20649, 20650, 22331; listed in `tools/hand_data.json`);
- plus pinned items (added at runtime).

That is roughly 500–650 items. For each item the generator also emits `maxNeededQty`: the largest total quantity of that item any single crate bundle or writ needs, summed across the whole recipe expansion (so a reagent used in two branches counts once with the combined quantity; e.g. 200 for Crafted Solid Shot). It is the minimum listing depth to read. Pinned items use a default depth target of one stack (configurable).

If no recipe source is available (see §6), the tracked set contains no materials and the craft route is off.

### Targeted scan

- A single **Scan** button. No `ReplicateItems` call of our own, so we never spend the shared full-scan cooldown.
- A queue sends one search at a time, waits on `C_AuctionHouse.IsThrottledMessageSystemReady()`, and backs off if the game reports a dropped request (event name to confirm in the forever branch's `AuctionHouseDocumentation.lua`).
- At ~100 searches/minute a full scan takes **about 5–7 minutes**, with a progress bar and a Stop button. To keep it fast in practice, the queue goes in priority order (crates and writs first, then their bundle and hand-in items, then deeper materials) and a **Quick scan** option skips items scanned within the freshness limit.
- **Two read paths**, chosen per item at runtime from `C_AuctionHouse.GetItemKeyInfo(itemKey).isCommodity`, so M2 does not wait on open question 2. `GetItemKeyInfo` can return nil until item data is cached: the queue then defers the item and retries after the item-info event (or takes the path from which result event the search fires). The result is stored as `isCommodity`.
  - **Commodities**: read `GetCommoditySearchResultInfo` price levels, calling `RequestMoreCommoditySearchResults` as needed, until `maxNeededQty` units are covered (or the listings run out).
  - **Item auctions** (e.g. crafted gear): read `GetItemSearchResultInfo`; store each auction's per-unit buyout and quantity, skipping bid-only auctions with no buyout. Buying goes through the item-auction purchase flow (§5).
- `qty` is the **total quantity listed**, taken from the search's total-quantity result (API to confirm in the forever branch), not from the levels read.
- Searches the player runs while browsing also update `min`, `qty`, `t` and history, and replace `depth` (and `depthT`) only if that search read at least `maxNeededQty` units.

### House detection

When the AH opens (`AUCTION_HOUSE_SHOW`):

1. If the player is in a zone listed as a neutral AH location, the house is **Neutral**. The list ships with Booty Bay, Gadgetzan and Everlook **[U, assumed from Classic]**, matched by `C_Map.GetBestMapForUnit("player")` with zone text as a fallback (`GetRealZoneText()` / `GetSubZoneText()` against the AHZones `zone` / `subzone` fields).
2. Otherwise it is the player's faction house (`UnitFactionGroup("player")`).
3. If an AH is somewhere the list doesn't cover, the addon asks once and remembers the answer. Until the list is checked in game, this ask-once fallback is the safeguard.

The detected house is shown in the AH tab header; clicking it corrects it. The last detected house is saved per character; tooltips and the standalone window use it, label it, and let the player switch.

### Storage (`ForevernomicsDB`, account-wide)

```
prices[region][ruleset][house][itemID] = {
  isCommodity,
  min, qty, t, source,               -- latest; qty = total quantity listed
  depth = { {unitPrice, qty}, ... },  -- price levels read, at least maxNeededQty units
  depthT,                            -- when depth was read (freshness for n > 1 units)
  history = { {t, min, qty}, ... }    -- every scan, pruned to 7 days
}
```

- **Region** from `GetCurrentRegion()`. **Ruleset**: the realm/ruleset name when available. If `GetRealmName()` is blank, the addon asks the player once per character which ruleset they are on (like the house fallback) and stores it in `ForevernomicsChar`, so prices from different rulesets never mix.
- If depth is older than the freshness limit but `min` is fresh, n units are costed as `min × n` and marked lower-confidence.
- **Freshness**: every price shows source and age. Prices older than the freshness limit are greyed and sort below fresh rows of similar cost (stale is a secondary sort key, not a multiplier).

### Startup check

The game writes whatever is in memory at logout, so an addon cannot stop a nil load from replacing the file. Instead, each character's per-character file (`ForevernomicsChar`, a different file from the account-wide `ForevernomicsDB`) records the account DB's last-seen save time and item count. If `ForevernomicsDB` loads empty while the character marker says data existed, the addon warns the player (so they can exit at once, without /reload, and restore the account file from a backup before logging in again, because the client writes the empty in-memory DB at exit) and carries on without crashing. The M0 cold-start test checks that the marker survives when the account DB is lost.

---

## 4. Valuation

All amounts are in copper, all prices from one house. The AH cut comes from `Data/Fees.lua` per house; deposits come from the game (§1).

### Item cost

```
totalCost(item, n) = min(
  buyCost(item, n),                -- walk depth for n units; for vendor items,
                                   --   min(vendorPrice × n, AH depth walk)
  craftCost(item, n)               -- if a usable recipe exists
)
craftCost(item, n) = Σ_reagents totalCost(reagent, crafts × reagentQty)
   where crafts = ceil(n / recipeYield)
perUnit(item, n)   = totalCost(item, n) / n
```

- Recipes in `Data/Recipes.lua` carry `yield` and per-reagent quantities. A variable yield is planned at its minimum (`yield`); `yieldMax` is also shipped.
- Recursion up to 4 levels, with cycle guards.
- **Shared reagents**: within one candidate route (one bundle or one writ), quantities of the same leaf item are added up across the whole expansion and the depth is walked once for that total, so the same cheap listings are never counted twice.
- The craft route is offered only for recipes one of the player's characters knows (setting, on by default). In v1, opening a profession window only records **which** recipes from `Data/Recipes.lua` a character knows; learning recipes missing from the table is the later Discovery module.
- **Missing prices**: if an item has too few listings for n units and no craft route, its cost is *unknown*. A bundle with an unknown cost is skipped; a crate or writ whose every route is unknown shows "no price".
- Every row shows which route won and by how much.

### Buy tab: cheapest progress

`repMult = 1 + 0.02 × diplomatRank` (Diplomat [L]); `favorMult = 1 + 0.05 × performanceRank` (Performance Bonus [L],
an expected value: each turn-in has a 5% chance per rank of double Favor). Both ranks are read from the Legacy talent
trees (C_Traits, see docs/research/favor-system.md, multipliers); a setting overrides them only when the read fails.

| Row | Cost (copper) | Ranked by |
|---|---|---|
| Crate | `cratePrice + min_b Σ totalCost(item_i, qty_i) − silverPayout` | cost ÷ (Favor × favorMult) |
| Writ | `writPrice + totalCost(handInItem, qty) − pouchEV` | cost ÷ (rep × repMult) |
| Sealed Writ | `sealedPrice + avgItemCost(tier) − pouchEV(tier)` | cost ÷ (tierRep × repMult), expected |
| Forged Delivery Receipt | `15 × bestFavorRate + cheapestEmptyCrate` | cost ÷ (50 × repMult), estimate |

- **Market's best rates** (used for the Receipt, sell-or-keep and deal-alert baselines), computed only from rows priced entirely from the AH, never from owned rows:
  - **bestFavorRate**: best gold per Favor among crate rows;
  - **bestRepRate**: best gold per reputation point among writ rows (including writs this character has already done, excluding the Sealed Writ and Receipt rows).
- **Sealed Writ average** covers writs of that tier with a known cost, excluding faction-locked writs; the row shows how many writs the average covers. Writs are one-time since the 2026-12-08 hotfix, so whether an envelope can open into a writ the character has already done (and what that writ is then worth) is [U]; the row is marked so until checked.
- Crates and writs are separate lists (Favor vs reputation). The Receipt row appears only from Friendly.
- Owned crates and writs (in bags) count as free; a toggle counts them at `sellNet` instead.
- Writs are one-time per character since the 2026-12-08 hotfix (`Rewards.writs.rule = "once"`, [L]): writs the character has completed are hidden, using `C_QuestLog.IsQuestFlaggedCompleted`. Expert writs need level 20 and Artisan writs level 35 (`Rewards.<tier>.minLevel`, [L]); writs above the character's level are flagged, not hidden.
- Faction-only writs are hidden on the wrong faction; the flags are [U] and overridable.
- Characters that have never filled a crate see a marker for the one-time Shipping Label bonus (+2,000 reputation, +50 Favor) [L], shown flat; whether Diplomat applies to it is [U]. The same goes for the two one-time quests added by the 2026-12-08 hotfix: "You're Hired!" (after Shipping Label, 3 more stocked crates: +3,000 reputation, +25 Favor, a Sealed Journeyman Writ; `Rewards.youreHired`) and "Special Deliveries" (after You're Hired!, 3 writs: +4,000 reputation, +30 Favor, a choice of Sealed Writ; `Rewards.specialDeliveries`), all [L] until measured (M1 checklist row 9a-f).
- Each row has a confidence mark: datamined (✓), learned from turn-ins (~), estimated (?). A row takes the weakest mark of its inputs, so writ rows show ? until turn-ins have corrected their pouch value.
- Silver payouts follow 0.5s per Favor [L]. Coin Pouch values [U]: the 2026-12-08 hotfix raised them to up to 1g / 2.5g / 6g, and the shipped means are the old ones scaled by the new caps. Writ reputation 175 / 225 / 300 per tier [L] (same hotfix). Artisan crate payouts [U]. All are corrected by turn-ins.

### Sell tab: what to list

```
sellNet(item)  = (min − undercut) × (1 − cutRate)      -- cutRate per house
```

- **Crates and writs the player has**: compare
  - "sell now" = `sellNet`, and
  - "do it yourself" rate = `(sellNet + fillCost − silverPayout) ÷ Favor` for a crate (writ: `(sellNet + handInCost − pouchEV) ÷ (rep × repMult)`), i.e. the owned item is costed at what selling it would bring.
  
  Marked **sell** if the do-it-yourself rate is worse than the market's best rate (bestFavorRate for crates, bestRepRate for writs), otherwise **keep**.
- **Crafted fill items and writ items the player can make**: profit per craft = `recipeYield × sellNet − craftCost(item, recipeYield)`.
- **Sales speed**: estimated from the 7-day history (how fast total listed quantity `qty` falls), or TSM sale rates when installed.
- **Suggested listing price** (per unit): just under the current minimum, floored at `(craftCost(item, recipeYield) ÷ recipeYield) ÷ (1 − cutRate)` for crafted items. Held crates and writs have no floor beyond the player's own choice. The deposit is shown but left out of v1 margins.
- Sealed (filled) crates are soulbound [L] and never valued as sellable.

### Shopping list and deal alerts

- **Shopping list**: a chosen row expands into every item and quantity to buy. The AH tab searches each item in turn; each purchase is a click.
- **Deal alerts**: after any price update, the rows that use the item are recomputed; a row alerts when its cost per Favor (or per reputation point) drops below the player's threshold. At most once per row per scan.

---

## 5. UI

### AH tab ("Forevernomics")

```
┌ Forevernomics ───────── Alliance · PvP ──── last scan 12m ─ [Scan] ┐
│ [Buy] [Sell] [Shopping list]                         filter: ____  │
│ Crates (gold per Favor)            │ Writs (gold per rep)          │
│  Apprentice Fabrics  2× Cured…  31c │  Dusky Bracers (Exp)    6c ? │
│  Expert Ingots       20× Mith…  44c │  Receipt (est.)        11c ? │
├────────────────────────────────────────────────────────────────────┤
│ details: chosen fill/route · cost breakdown · source & age         │
└────────────────────────────────────────────────────────────────────┘
```

- Header: detected house (click to correct), last scan age, **Scan** (with Quick scan option), which becomes a progress bar with Stop while running.
- Click: details panel. Double-click: Blizzard search for the item. Shift-click: add to shopping list. Right-click: pin/unpin.
- Shopping list: items still to buy, a **Next** button, and a buy button per item, one click per purchase:
  - commodities: Blizzard's commodity buy and confirm (`StartCommoditiesPurchase` → `ConfirmCommoditiesPurchase`);
  - item auctions: buy the cheapest listed auction with a buyout.
- Sell sub-tab: sell now vs do it yourself, margin, suggested price; a button opens Blizzard's Sell tab with the item.
- Colours: green for best deals/alerts, grey for stale prices.

### Standalone window

- `/fn` (alias `/forevernomics`), or the addon-compartment menu if Forever has one, otherwise a small minimap button.
- Same Buy/Sell/Shopping list views from the last scan, read-only, for the last detected house (switchable), scan age prominent. The shopping list carries over to the AH. Draggable; position and size saved.
- Built as a tab host, so a Suggestions tab can become the default later.

### Tooltips

Price lines for tracked and pinned items only. All additions are made outside combat only (`TooltipDataProcessor.AddTooltipPostCall`).

- Every tracked item: price, age, source, 7-day low/high.
- Crate: best fill, gold per Favor, whether it is in the current top 5.
- Writ: gold per reputation point, done/available (one-time) and level requirement, required item, warning if the player's copy is soulbound.
- Fill item / material: "used by: Expert Ingots crate (20×), 3 writs".

### Commands, alerts and settings

- `/fn` opens the window; `/fn pin <item link>` and `/fn unpin <item link>`; `/fn probe` (§7).
- Alerts: a chat line, a highlighted row, an optional sound.
- Settings (Blizzard Settings panel): deal thresholds (per Favor, per reputation point), craft only known recipes, owned items free vs at sale value, Diplomat and Performance Bonus ranks (only when reading them fails),
freshness limit, price sources on/off (Auctionator, TSM), alert sound.

---

## 6. Data generation

`tools/gen_data.py` writes `Data/*.lua` (except `Overrides.lua`) with a version stamp from pinned source files, through one adapter per source. It compares sources and **fails on any mismatch not settled in `Data/Overrides.lua`**. Each override records the chosen value, the reason and a confidence label (e.g. Artisan Ore bundle 11370 vs 11099). Server-side changes announced in Blizzard's hotfix notes go into `tools/hotfixes.json` (hand-edited, one dated and sourced entry per set of notes): the generator applies its values on top of the sources (a hotfixed path is never a source mismatch; an override on it goes to REVIEW; it warns "move the path from set to affects" once a source shows the new value, so the entry keeps its cut-off), and in-game ingest ignores evidence older than the latest entry touching a value.

| Source | Use | Status |
|---|---|---|
| Warlune `data/catalog.json` (MIT) | crates, writs | required, primary |
| Warlune `data/recipes.json` (MIT) | recipes | cross-check for wago.tools |
| Waylay `data/writs.json` and others (MIT) | crates, writs (cross-check); reward constants for `Data/Rewards.lua` | required |
| wago.tools DB2 CSV, Forever client (product `wowf`, pinned build) | **recipes** (reagents, quantities, yield), vendor prices | required for M1 |
| Hotfix log (`tools/hotfixes.json`) | server-side values from Blizzard's hotfix notes (first entry: 2026-12-08 writ changes), applied on top of the sources; dates for ingest's cut-offs | hand-edited |
| Hand data (`tools/hand_data.json`) | AH zones, fee cuts, reward item IDs, faction writs, vendor list, excluded spells, confidence labels | required, hand-edited |
| Wowhead (`wowhead.com/forever`) | — | not used: terms forbid automated access (checked 2026-11-30) |
| Forever datamine export | recipes | possible later; permission to confirm |
| In game | which known recipes each character has; turn-in Favor/reputation/money | corrects shipped values at runtime |

**wago.tools adapter rules.** Download only the DB2 CSV tables needed (`SpellReagents`, `SpellEffect`, `SkillLineAbility`, `SpellName`, `ItemSparse`) for one pinned Forever build, through the `/db2/{table}/csv` routes its `robots.txt` allows. Re-check `robots.txt` before a run (it also allows `/api/`). Cache locally and hash-check each file, so each table is fetched once per Forever build. `py tools/gen_data.py outdated` (run by devwatch at start) reads the latest `wowf` build from `/api/builds`; for a newer build it builds into a temporary folder and reports whether the generated data changes. A build whose generated data is identical is listed under the wago pin's `equivalent`, so in-game records from it are accepted. It also reports pinned GitHub files that changed upstream. Credit wago.tools in `CREDITS.md`, noting the data is Blizzard client data. If wago.tools is unavailable, the generator can still build with no recipe table: the tracked set then has no materials and the craft route is off.

**Settled data rules (M1).**
- Vendor price per unit = `ItemSparse.BuyPrice ÷ VendorStackCount` (Warlune's vial prices are per stack of 5 and are settled as overrides).
- A value present in one source and missing in another counts as a mismatch, so it needs an override with a confidence label.
- Item names are shipped from the primary source and never compared.
- Sealed Writs, Coin Pouches, per-tier reputation and level requirement, the writ rule (one-time), the receipt, the first-crate bonus, the one-time quests You're Hired! and Special Deliveries, currency and faction IDs and silver per Favor live in `Data/Rewards.lua`. `Writs[*].rep` is derived from `Rewards[tier].rep`.

Do not use Classic recipes: Forever reworked many of them.

Values that are uncertain or may change (Blizzard said on 2026-11-19 it is "taking a hard look" at the trade factions) stay data-driven and overridable.

---

## 7. Testing

- **Unit tests**: Valuation and Market get **busted** tests with price fixtures: buy vs craft, multi-yield recipes (buy, craft, profit per craft, listing floor), shared reagents across branches, vendor vs AH, depth walk for n units, stale depth with fresh min, unknown prices, crates, writs, Receipt, Sealed Writ averages, sell-or-keep, fee rates per house.
- **Game access**: all game calls go through `Core/API.lua`, so tests swap in stubs.
- **CI**: GitHub Actions runs luacheck and busted on every push.
- **In game**: `/fn probe` prints the open questions below; each milestone has a manual checklist run on Forever.

### To check in game

1. Can `C_AuctionHouse.SendSearchQuery` run from the queue (timer/callback) without a click? If not, the Scan button sends one batch per click.
2. Are writs and Sealed Writs commodities or item auctions? (`C_AuctionHouse.GetItemKeyInfo(C_AuctionHouse.MakeItemKey(264011))`, guarded for a nil result, then `.isCommodity`)
3. AH cut and deposit per house (Alliance, Horde, Neutral).
4. Neutral AH locations, and house detection at each AH.
5. Ruleset identifier (`GetRealmName()`, `GetNormalizedRealmName()`), region.
6. The dropped-search event name and the real search throttle.
7. Artisan, blue and Elite sealed-crate Favor and silver; Expert values.
8. ~~Daily writ rule~~: answered by the 2026-12-08 hotfix notes (writs are one-time; Expert need level 20, Artisan 35). Verify in game when convenient.
9. Artisan Ore bundle: Dark Iron Ore 11370 or 11099.
10. Requirements of the generic Waylaid Crate (248549) and Waylaid Herbs (275642).
11. Coin Pouch values (raised by the 2026-12-08 hotfix).
12. Favor/reputation per character or account-wide; whether Favor vendor rewards are BoE.
13. Faction-only writs (264136, 264139, 264156, 264159).
14. `C_AuctionHouse.SupportsCopperValues()`; listing durations.
15. SavedVariables cold-start loss on the current build.
16. Official Auctionator build or a fork.
17. Whether Diplomat applies to the Shipping Label reputation.
18. The search result's total-quantity API, for `qty`.

---

## 8. Milestones

| | Milestone | Content |
|---|---|---|
| M0 | Skeleton | toc, DB load checks + per-character marker, `/fn`, `/fn probe`, `Core/API.lua`, CI; cold-start test on the checklist |
| M1 | Data | generator + adapters (MIT catalogs, wago.tools, hand data), overrides; generated crate, writ, recipe, tracked-set (with `maxNeededQty`), vendor, zone and fee tables, with tests |
| M2 | Scanning | AH tab shell (header, house, ruleset fallback, Scan/Quick scan, progress, Stop); search queue with both read paths; house detection; storage; 7-day history; `/fn pin` |
| M3 | Valuation + Buy tab | totalCost (buy or craft, shared reagents, vendor), vendor provider, known-recipe recording; crate, writ, Sealed Writ and Receipt rankings |
| M4 | Sell, shopping list, alerts | Sell tab, shopping list with both purchase flows, deal alerts, pin from the AH tab |
| M5 | Window, tooltips, settings, providers | standalone window, tooltips, Settings, Auctionator and TSM providers with precedence |
| M6 | 1.0 | turn-in corrections, polish, packaging (CurseForge, Wago; the package excludes `dev/` (the developer helper addon) and `tools/`) |

---

## 9. Later

- **Suggestions page** as the main page: the current 5 best crates and 5 best writs; later the most profitable crafts (e.g. Alchemy potions, Cooking food), by adding a profession's products to the tracked set and reusing the craft-cost valuation.
- **Discovery module**: learn not-yet-seen items in game (tooltips, recipes).
- **In-game price-history graph** from the 7-day history.
- **Price sharing between players**, feasible with limits (see [`research/addon-comms.md`](research/addon-comms.md)):
  - first version: **guild only** (`C_ChatInfo.SendAddonMessage`, GUILD), opt-in;
  - one prefix, hello/query/price-batch messages of at most ~240 bytes, ~20 items each; a full tracked set (~500–650 items) is ~25–35 messages, about 15–35 s at ~1 message/s after an initial burst, so sync sends only items newer than the peer's;
  - own scans only (no relaying), house-tagged, sanity-checked against the receiver's 7-day median, stored separately and never overriding a fresh own scan;
  - needs a two-account in-game test of rate limits, sender names, lockdown and cross-faction reach first;
  - possible extensions after that: party/raid, whispers to friends; public channels only after an in-game probe.
- *Research suggestion, not a user decision:* a companion tool fed by the Blizzard Game Data API (`dynamic-forever-{region}`), imported via SavedVariables.
