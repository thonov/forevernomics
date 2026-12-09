> Research snapshot from 2026-11-30, produced while designing Forevernomics. Where it differs from [`../design.md`](../design.md), the design wins (for example, the design uses targeted searches only and no full `ReplicateItems` scan).

# Forevernomics design brief (synthesis as of 2026-11-30)

**Scope note.** The user wants Forevernomics to help players navigate the economy for both old and new items in WoW: Forever. Crates, writs and Merchant's Favor are therefore one module of a general economy addon, not the whole product.

**Confidence labels used below:**
- **[C] CONFIRMED:** a primary source (Blizzard UI source, the Blizzard Game Data API) or several independent datamine-based catalogs agree.
- **[L] LIKELY:** several community sources or addons agree, but nothing primary backs it.
- **[U] UNCERTAIN:** a single source, an estimate, or sources conflict.

**Research limits.** The research sessions could not reach wowhead.com, warcraft.wiki.gg, CurseForge, Wago, foreverchanges.pro, news.blizzard.com, wago.tools or daybreakforever.com. Claims about those sites come from search snippets. The strongest evidence comes from:
- the Blizzard UI source mirror (Gethe/wow-ui-source, `forever` branch);
- AidVir's Blizzard Game Data API snapshot;
- three independently built crate and writ catalogs, compared row by row.

---

## 1. Client and Auction House API facts

| Fact | Conf. | Source |
|---|---|---|
| Forever runs on the **modern (Mainline-family) client**, not Classic Era 1.15. Version 1.60.1, latest build seen 71139 (2026-11-25). Internal game type is `camelot`. | [C] | https://github.com/Gethe/wow-ui-source/tree/forever , https://github.com/Gethe/wow-ui-source/blob/forever/version.txt , https://github.com/Gethe/wow-ui-source/blob/forever/Interface/AddOns/Blizzard_GarrisonUI/Blizzard_GarrisonUI.toc |
| `WOW_PROJECT_ID == WOW_PROJECT_CAMELOT == 18` | [C] | https://github.com/Gethe/wow-ui-source/blob/forever/Interface/AddOns/Blizzard_ProjectConstants/Camelot/ProjectConstants.lua |
| `## Interface: 16001`. A plain `<Addon>.toc` works; every crate and writ addon inspected ships one. `_Camelot.toc` is recognised by the BigWigs packager. `_Forever.toc` and `_Mainline.toc` are unverified. | [C] interface number; [L] plain TOC; [U] suffixes | https://github.com/Questie/Questie/blob/master/Questie_Forever.toc , https://github.com/BigWigsMods/packager/blob/master/README.md , https://github.com/footox/GoldFinderForever/blob/develop/GoldFinderForever.toc |
| **Modern `C_AuctionHouse` only.** The legacy `QueryAuctionItems` / `GetAuctionItemInfo` / getAll path does not exist. | [C] | https://github.com/Gethe/wow-ui-source/blob/forever/Interface/AddOns/Blizzard_APIDocumentationGenerated/AuctionHouseDocumentation.lua , https://github.com/Everloot/everloot/pull/15 |
| Full-scan functions: `ReplicateItems`, `GetNumReplicateItems`, `GetReplicateItemInfo` (returns ..., buyoutPrice, ..., itemID, hasAllInfo), `REPLICATE_ITEM_LIST_UPDATE` | [C] | AuctionHouseDocumentation.lua (above) |
| Search, commodity and item functions: `SendSearchQuery`, `SearchForItemKeys`, `MakeItemKey`, `GetItemKeyInfo`, `GetItemCommodityStatus`, `GetCommoditySearchResultInfo`, `GetItemSearchResultInfo`, `RequestMoreCommoditySearchResults`, `StartCommoditiesPurchase`/`ConfirmCommoditiesPurchase`, `PostCommodity`, `SupportsCopperValues`, `IsThrottledMessageSystemReady` | [C] | same |
| Forever has its own AH category data. Battle Pets, Gems, Glyphs and Housing are removed; Projectile/Ammo, Relic and reagent containers are added. | [C] | https://github.com/Gethe/wow-ui-source/blob/forever/Interface/AddOns/Blizzard_AuctionHouseUI/Camelot/Blizzard_AuctionData.lua |
| **All crates and their fill materials are AH commodities.** | [L] (addon code) | https://github.com/ulkden/waylaid-crate-scanner (`Scanner.lua`, `Purchase.lua`) |
| **`ReplicateItems` behaviour on Forever:** <ul><li>About 1 call per 15 minutes per account, and every call counts, answered or not (ForeverFlip uses 920 s).</li><li>`REPLICATE_ITEM_LIST_UPDATE` does not always fire, so poll `GetNumReplicateItems`.</li><li>Answers can take minutes.</li><li>Results run to about 210k rows and do include commodities.</li></ul> | [L] (one detailed empirical source; DayTrader's "unmeasured" note is superseded) | https://github.com/ErorNya/ForeverFlip (`docs/how-it-works.md`) , https://github.com/PonchoAndy/DayTrader/issues/134 |
| Search throttle is about 100 searches per minute. | [U] (one addon) | https://github.com/ulkden/waylaid-crate-scanner |
| Gear is priced in whole silver; commodities can carry copper. | [U] | ForeverFlip docs; check `SupportsCopperValues()` |
| **There are no realms.** Each region has rulesets (1 PvP, 2 Normal, 3 RP, 15 RP-PvP), and each ruleset has **three AH houses: Alliance, Horde and Neutral** (EU PvP house IDs 110, 113, 116). `GetRealmName()` can be blank. | [C] (Blizzard API data) for houses; [L] for the blank realm name | https://github.com/AidVir/wow-forever-favor , https://github.com/ckpei7ka/WritCrateProfit (`docs/FOREVER.md`) |
| An out-of-game price feed exists: the Blizzard Game Data API `/data/wow/ruleset/{id}/auctions/{house}` and `/commodities` in namespace `dynamic-forever-{region}`, refreshed about hourly. | [C] | https://github.com/AidVir/wow-forever-favor |
| AH actions (post, buy, cancel) need a hardware event. Addons cannot make network calls; data leaves the game only through SavedVariables. | [C] | https://github.com/edloidas/wow-artisan/issues/1 |
| **SavedVariables can come back nil on a cold start.** This was reproduced with a minimal probe on build 69913. | [L] | https://github.com/Questie/Questie/blob/master/docs/saved-variables-investigation.md |
| 12.x-style secret values exist, for example in tooltips during combat. AH and crafting are out of combat, so the impact is low, but tooltip hooks still need guards. | [C] | https://github.com/Questie/Questie/blob/master/docs/forever-tooltip-secrets.md |
| **Tradeskill:** modern `C_TradeSkillUI`. The working pattern is `GetRecipeInfo` → `GetRecipeSchematic(rid,false).reagentSlotSchematics[i].reagents[1].itemID` and `.quantityRequired`. `GetAllRecipeIDs` is not in the documentation, so guard it and fall back to `GetFilteredRecipeIDs`. Recipes can only be read while the profession window is open. Skill lines come from `C_SkillInfo`. | [C] API; [L] pattern; [U] `GetAllRecipeIDs` | https://github.com/Gethe/wow-ui-source/blob/forever/Interface/AddOns/Blizzard_APIDocumentationGenerated/TradeSkillUIDocumentation.lua , https://github.com/footox/GoldFinderForever/blob/develop/GoldFinder.lua |
| **Tooltips:** `C_TooltipInfo.GetItemByID`, `GetBagItem` and `GetMerchantItem`, plus `TooltipDataProcessor.AddTooltipPostCall`. `TooltipUtil.SurfaceArgs` is absent. | [C] | https://github.com/Gethe/wow-ui-source/blob/forever/Interface/AddOns/Blizzard_APIDocumentationGenerated/TooltipInfoDocumentation.lua , Questie docs |
| Other APIs present: `C_QuestLog.IsQuestFlaggedCompleted`, `GetQuestObjectives`, `C_Item.IsBound`, `C_Container.GetContainerItemInfo().isBound`, `C_CurrencyInfo.GetCurrencyInfo` | [C] | https://github.com/Gethe/wow-ui-source/tree/forever/Interface/AddOns/Blizzard_APIDocumentationGenerated |

**What this means for scanning:**
1. **Baseline snapshot.** Run one `ReplicateItems` full scan per 15 minutes or more, read in paced slices by polling `GetNumReplicateItems`. Hook other addons' `ReplicateItems` calls so their scans can be reused (as ForeverFlip does), because every call burns the shared cooldown. This gives the minimum price for every item, old and new.
2. **Exact order-book depth for the item set in use** (about 30 crates, about 113 materials, writs). Use throttled `SendSearchQuery` and walk `GetCommoditySearchResultInfo` so that buying N units is priced exactly. Gate every search on `IsThrottledMessageSystemReady`. The full set takes about 2 minutes.
3. **Instant estimates without opening the AH.** Read prices from Auctionator or TSM (section 5).
4. **Price keys.** Key every stored price by `{region, ruleset, house}` plus a timestamp, never by realm name.

---

## 2. Waylaid Crate data

**System summary:**
- **Drops.** Crates drop from mobs of level 10 and up, and from world chests. The tier follows the mob's level. A bug that stopped dungeon drops was hotfixed in mid-November on Blizzard's running hotfix page. [C]
  - https://outof.games/realms/forever/auctions/waylaid-crates/
  - https://us.forums.blizzard.com/en/wow/p/30831545
- **Filling and turn-in.** Fill a crate with **one** bundle from its list. It becomes a Sealed crate, which binds on pickup. Turn that in for **Merchant's Favor plus silver, with no reputation**. [C]
  - https://mobalytics.gg/wow-forever/guides/waylaid-crates-explained
  - https://www.zockify.com/forever/waylaid-crates/
- **White and green fills.** Gathered bundles (Herbs, Ore, Textiles, Curiosities) produce a white sealed crate. Crafted bundles (Fabrics, Ingots, Parts) produce a green one, which pays **double**. [L]
  - https://metammo.com/wow-forever/waylaid-crates
- **Turn-in NPCs.**
  - Alliance: Marcy Baker (NPC 256390), Three Corners, Redridge. [C]
  - Horde: Dokimi (NPC 256386 [L], found in two addons), Crossroads area. Coordinates conflict. [U]
  - https://www.wowhead.com/forever/npc=256390/marcy-baker
  - https://github.com/adairclark-design/ForeverHub
  - https://github.com/buildthehomelab/wow-mod-supply-logistics
- **Tradability.**
  - **Empty crates are tradable.** All 30 IDs are live on all three houses in the Blizzard API data. [C] https://github.com/AidVir/wow-forever-favor (`data/prices.json`)
  - **Sealed crates (IDs 248765–248779) are soulbound.** [L] https://foreverchanges.pro/item/248775/sealed-apprentice-crate , ForeverHub
  - Empty crates stack to 5. [L]
- **Caps.** No daily or weekly cap on crates or Favor has been reported. [U] (no reports either way)

**Favor and silver payouts:**

| Tier | Req. level | White Favor | Green Favor | Silver (white / green) | Conf. |
|---|---|---|---|---|---|
| Apprentice | 10 | 5 | 10 | 2.5s / 5s | [C] Favor; [L] silver |
| Journeyman | 10 | 10 | 20 | 5s / 10s | [C] Favor; [L] silver |
| Expert | 20 | 15 | 30 | 7.5s / 15s | [L] (not datamined) |
| Artisan | 35 | 20? | 40? | 10s? / 20s? | [U] (estimate everywhere) |

- Silver follows 0.5s per Favor. This is corroborated by MerchantMaster's "Verified Beta P2" table. [L]
- Payouts for blue (rare) and "Elite" sealed crates are unknown. [U]
- Sources:
  - https://www.wowhead.com/forever/guide/azeroth-commerce-authority-reputation-professions
  - https://github.com/JustBenji/MerchantMaster (`Data_CratesAndWrits.lua`)
  - https://outof.games/realms/forever/auctions/waylaid-crates/?tier=artisan

**Crate catalog: 30 fillable crates [C].** There are 18 white and 12 green. IDs run 248682–248699 and 248702–248713; 248700 and 248701 are unused. Each crate takes ONE bundle, written as quantity × name (item ID). Three catalogs agree with 0 bundle differences:
- Warlune `data/catalog.json` (MIT; from the daybreakforever datamine, re-audited at build 70755): https://github.com/Warlune/forever-waylaid-addon
- FWC `Data/Crates.lua` (no licence): https://github.com/KBSWoWForeverAddons/ForeverWritsAndCrates
- Waylay `data/` (MIT): https://github.com/tylxr59/Waylay

| ID | Crate | Lvl | Seal | Bundles |
|---|---|---|---|---|
| 248682 | Apprentice Herbs | 10 | W | 20 Peacebloom (2447) / 20 Silverleaf (765) / 10 Earthroot (2449) / 10 Mageroyal (785) / 10 Briarthorn (2450) |
| 248683 | Apprentice Ore | 10 | W | 20 Copper Ore (2770) / 20 Tin Ore (2771) |
| 248684 | Apprentice Textiles | 10 | W | 40 Linen Cloth (2589) [U: reported unfillable] / 20 Light Leather (2318) |
| 248685 | Apprentice Curiosities | 10 | W | 20 Strange Dust (10940) / 4 Greater Magic Essence (10939) / 6 Small Glimmering Shard (10978) / 2 Large Glimmering Shard (11084) |
| 248686 | Journeyman Herbs | 10 | W | 10 each: Stranglekelp (3820) / Bruiseweed (2453) / Wild Steelbloom (3355) / Grave Moss (3369) / Kingsblood (3356) |
| 248687 | Journeyman Ore | 10 | W | 10 Silver Ore (2775) / 20 Iron Ore (2772) |
| 248688 | Journeyman Textiles | 10 | W | 20 Wool Cloth (2592) / 40 Silk Cloth (4306) / 20 Medium Leather (2319) |
| 248689 | Journeyman Curiosities | 10 | W | 20 Soul Dust (11083) / 4 Greater Astral Essence (11082) / 6 Small Glowing Shard (11138) / 2 Large Glowing Shard (11139) |
| 248690 | Earthly Expert Herbs | 20 | W | 20 Liferoot (3357) / 10 Fadeleaf (3818) / 10 Goldthorn (3821) / 10 Khadgar's Whisker (3358) |
| 248691 | Flowering Expert Herbs | 20 | W | 10 Wintersbite (3819) / 10 Firebloom (4625) / 20 Purple Lotus (8831) / 10 Arthas' Tears (8836) |
| 248692 | Expert Ore | 20 | W | 10 Gold Ore (2776) / 20 Mithril Ore (3858) |
| 248693 | Expert Textiles | 20 | W | 40 Mageweave Cloth (4338) / 20 Heavy Leather (4234) |
| 248694 | Expert Curiosities | 20 | W | 20 Vision Dust (11137) / 4 Greater Mystic Essence (11135) / 6 Small Radiant Shard (11177) / 2 Large Radiant Shard (11178) |
| 248695 | Earthly Artisan Herbs | 35 | W | 10 Golden Sansam (13464) / 20 Sungrass (8838) / 10 Blindweed (8839) / 10 Ghost Mushroom (8845) / 10 Gromsblood (8846) |
| 248696 | Flowering Artisan Herbs | 35 | W | 20 each: Dreamfoil (13463) / Mountain Silversage (13465) / Plaguebloom (13466) / Icecap (13467) |
| 248697 | Artisan Ore | 35 | W | 10 Truesilver Ore (7911) / 20 Thorium Ore (10620) / 20 Dark Iron Ore (11370) — **[U]: 11099 is accepted instead by some catalogs** |
| 248698 | Artisan Textiles | 35 | W | 40 Runecloth (14047) / 20 Thick Leather (4304) / 20 Rugged Leather (8170) |
| 248699 | Artisan Curiosities | 35 | W | 20 Dream Dust (11176) / 4 Greater Nether Essence (11175) / 6 Small Brilliant Shard (14343) / 2 Large Brilliant Shard (14344) |
| 248702 | Apprentice Fabrics | 10 | G | 2 Cured Light Hide (4231) / 20 Bolt of Linen Cloth (2996) |
| 248703 | Apprentice Ingots | 10 | G | 20 Copper Bar (2840) / 20 Tin Bar (3576) / 10 Bronze Bar (2841) |
| 248704 | Apprentice Parts | 10 | G | 16 Handful of Copper Bolts (4359) / 16 Copper Tube (4361) / 4 Copper Modulator (4363) |
| 248705 | Journeyman Fabrics | 10 | G | 6 Bolt of Woolen Cloth (2997) / 10 Bolt of Silk Cloth (4305) / 2 Cured Medium Hide (4233) |
| 248706 | Journeyman Ingots | 10 | G | 10 Silver Bar (2842) / 20 Iron Bar (3575) |
| 248707 | Journeyman Parts | 10 | G | 8 Bronze Tube (4371) / 7 Whirring Bronze Gizmo (4375) / 4 Bronze Framework (4382) / 45 Gold Power Core (10558) |
| 248708 | Expert Fabrics | 20 | G | 8 Bolt of Mageweave (4339) / 2 Cured Heavy Hide (4236) |
| 248709 | Expert Ingots | 20 | G | 20 Mithril Bar (3860) / 15 Steel Bar (3859) / 10 Gold Bar (3577) |
| 248710 | Expert Parts | 20 | G | 8 Iron Strut (4387) / 5 Mithril Tube (10559) / 12 Unstable Trigger (10560) / 5 Mithril Casing (10561) |
| 248711 | Artisan Fabrics | 35 | G | 8 Bolt of Runecloth (14048) / 2 Cured Thick Hide (8172) |
| 248712 | Artisan Ingots | 35 | G | 2 Dark Iron Bar (11371) / 10 Truesilver Bar (6037) / 20 Thorium Bar (12359) |
| 248713 | Artisan Parts | 35 | G | 5 Thorium Widget (15994) / 5 Truesilver Transformer (18631) / 2 Thorium Tube (16000) |

**Related item and quest IDs:**
- **Sealed crates 248765–248779** [L], in three blocks of five:
  - 248765–69: white
  - 248770–74: green
  - 248775–79: presumably blue
  - Within each block the order is Apprentice, Journeyman, Expert, Artisan, Elite.
  - https://github.com/Tylesser/CommerceAuthority (`Data.lua`) , ForeverHub
- **Sealed-crate turn-in quests, white / green** [U] (MerchantMaster):
  - Apprentice: 91899 / 91904
  - Journeyman: 91900 / 91905
  - Expert: 91901 / 91906
  - Artisan: 91902 / 91907 (marked unconfirmed by MerchantMaster)
  - Wowhead's quest 91900, "A Sealed Crate", rewards 10 Favor, which matches Journeyman white. https://www.wowhead.com/forever/quest=91900/a-sealed-crate
- **Generic "Waylaid Crate" (248549):** read its label to turn it into one of the 30 typed crates. [U]
- **"Waylaid Herbs" (275642):** its requirements are stored on the server only and cannot be datamined. [U] https://github.com/Tylesser/CommerceAuthority
- **Shipping Label: item 280179** [U] (MerchantMaster). It is given **once per character, for the first filled crate**, and is worth 2,000 rep plus 50 Favor. [L] The resolution is first crate only, not first crate or writ.
  - https://conquestcapped.com/guides/wow-forever/wow-forever-merchants-favor/
  - https://mobalytics.gg/wow-forever/profile/medieval-marty/guides/merchant-s-favour-and-waylaid-crate-full-guide

---

## 3. Craftsman's Writ data

**System summary:**
- **Items.** Each writ is a Rare item, "Craftsman's Writ: <Item>", that starts a quest. Deliver the writ's requested item to a specific customer NPC somewhere in the world. You do not need the profession yourself. [C] The quest is **one-time** since the 2026-12-08 hotfix (daily before it). [L] (Blizzard's notes; see the one-time rule)
  - https://www.wowhead.com/forever/item=264015/craftsmans-writ-free-action-potion
  - https://epiccarry.com/blogs/craftsmans-writ/
- **Rewards.** A writ gives **reputation plus a Coin Pouch, with no Merchant's Favor**. [C]
  - https://conquestcapped.com/guides/wow-forever/wow-forever-craftsmans-writs/
  - https://foreverchanges.pro/merchants-favor
- **Count and IDs.** There are **150 writs, item IDs 264011–264160** [C]. Warlune, FWC and Waylay agree row by row, and all 150 are live on the Alliance and Horde AH (142 on Neutral). ForeverHub's count of 142 is stale.

| Tier | Item IDs | Count | Rep | Req. level | Typical craft skill |
|---|---|---|---|---|---|
| Journeyman | 264011–264055 | 45 | 175 (was 75) | none stated | about 100–170 |
| Expert | 264056–264115 | 60 | 225 (was 125) | 20 | about 180–225 |
| Artisan | 264116–264160 | 45 | 300 (was 200) | 35 | about 230–310 |

- The tier boundaries are [C] (datamined catalogs). The rep values are server-side, not in the client data: the old
  75/125/200 came from the catalogs, and the **2026-12-08 hotfix** raised them to 175/225/300 and added the level
  requirements. [L] (Blizzard's notes, https://news.blizzard.com/en-us/article/24315281/wow-forever-hotfixes-december-8-2026; kept in `tools/hotfixes.json`, measured in
  game by M1 checklist row 9a-e). The upstream catalogs still show the old values.
- **2026-12-08 hotfix** (notes posted 2026-12-09 01:09 UTC; client build 1.60.1.71346, whose client tables are the
  same as 71309's for our data) [L]:
  - writs are one-time quests (were daily); rep and level as in the table; Coin Pouch gold up to 1g / 2.5g / 6g (was up
    to 50s / 1g / 2g);
  - new one-time quest **You're Hired!** (after Shipping Label: stock 3 more crates): 3,000 rep, 25 Favor and a Sealed
    Journeyman Writ;
  - new one-time quest **Special Deliveries** (after You're Hired!: fulfil 3 writs): 4,000 rep, 30 Favor and a choice of
    Sealed Writ;
  - crates filled with Wool, Silk, Mageweave or Runecloth, or Golden Power Cores, gave a lower-tier sealed crate than
    intended; fixed.
- **Quantity.** 149 writs ask for 1 item. **Crafted Solid Shot (264037) asks for 200 of item 8069.** [C] (three catalogs)
- **Quest IDs.** Quest ID = item ID − 169800, **except Elixir of Ogre's Strength (264011), which uses quest 94004**. [C] Use the catalog values; do not compute them.
- **Profession order within a tier.** Alchemy, Blacksmithing, Engineering, Leatherworking, Tailoring. [U] Per-profession counts conflict between 30 each and 28/29/31.
- **Sealed Writs (world-drop envelopes).** 262888 Journeyman, 262889 Expert, 262890 Artisan. Each opens into a random writ of its tier. [C] All three are tradable and listed on every house.
- **Tradability.** Writs and Sealed Writs are tradable [C]. **The requested item must not be soulbound.** Equipping it, or buying it back from a vendor, makes it ineligible. [L] (several forum reports and Wowhead)
  - https://us.forums.blizzard.com/en/wow/t/craftsmans-writ-soulbound-issue/2426957
  - https://www.wowhead.com/forever/guide/professions/craftsmans-writs-overview-recipes-rewards
- **One-time rule.** Since the 2026-12-08 hotfix each writ can be completed once per character. [L] (Blizzard's notes) Before it, most sources said each distinct writ could be completed once per day. A Sealed Writ opens into a random writ of its tier; whether it can open into one the character has already done is not known. [U]
- **Faction-only writs.** WritPlanner flags 264136 and 264139 as Horde-only and 264156 as Alliance-only. Its flag on 264159 conflicts with its own price data. [U] https://github.com/OlathVlos/WritPlanner
- **Coin Pouch expected value:**
  - Since the 2026-12-08 hotfix a pouch pays up to 1g / 2.5g / 6g (Journeyman / Expert / Artisan). The shipped
    values scale the old means by the new caps: 6,972c / 18,773c / 45,141c. [U] Measured in game (M1 row 9.11).
  - Before the hotfix: Journeyman about 35s (3,486c and 3,536c in two sources) [L]; Expert about 75s [L]; Artisan
    about 1.50g (15,047c) according to Waylay, but 7,480c according to MerchantMaster [U].
  - Pouch item IDs 284584, 284585 and 284586 (Journeyman, Expert, Artisan). [U]
  - https://github.com/tylxr59/Waylay (`data/faction.json`) , https://github.com/JustBenji/MerchantMaster
- **Full table (150 rows):** use Warlune `data/catalog.json` (MIT) or Waylay `data/writs.json` (MIT). Both contain the item ID, quest ID, required item ID and quantity, and rep. Customer NPCs and coordinates are in FWC (no licence) and WaylaidWritRoute (MIT), where 30 of the 150 locations are unknown. Recipes for the requested items are reworked in Forever; read them in game with `GetRecipeSchematic` or take them from a Forever database. Do not use Classic recipes. [U]

---

## 4. Economy mechanics for valuing crates against writs

- **Two currencies, two tracks.** [C]
  - Crates give Favor, which buys recipes (about 30–360 Favor each), the pack mount (6,000 Favor, needs Exalted, level 60 and Journeyman Riding), and other cosmetics.
  - Writs give rep, which gates the receipt at Friendly, the mount at Exalted, and possibly some recipes [U].
  - https://www.method.gg/wow-forever/azerorth-commerce-authority-and-durotar-supply-and-logistics-reputation-guide
  - https://www.hardcorehelper.com/forever/guides/merchants-favor-reputation-guide
- **Currency and faction IDs.** [L] (several addons; verify in game)
  - Merchant's Favor currency ID **3402**.
  - Azeroth Commerce Authority faction **2586** (Alliance).
  - Durotar Supply and Logistics faction **2587** (Horde).
  - https://github.com/robertwaltham/Crate-O-Matic , https://github.com/Tylesser/CommerceAuthority
- **Rep thresholds.** Standard Classic values: 3,000 to Friendly, 6,000 more to Honored, 12,000 to Revered and 21,000 to Exalted (42,000 from Neutral). No weekly cap or diminishing returns have been reported. [L]
  - https://dving.net/guides/wow-forever-azeroth-commerce-authority-reputation
- **Converting Favor into rep: the Forged Delivery Receipt** (item 262902). [L] (FWC, Waylay, MerchantMaster; the "15 gold" price on one site is wrong)
  - Costs 15 Favor, needs Friendly, binds on pickup, stacks to 20.
  - Use it on **any empty** crate to get a Notarized Shipping Container (item 262917 [U]). Turning that in (quest 93862 [U]) gives **+50 rep**.
  - The resulting exchange rate is: rep cost = (15 × gold-per-Favor + cheapest empty crate price) / 50 per rep.
  - https://foreverchanges.pro/item/262902/forged-delivery-receipt
- **Forger's Quill.** Costs 15 Favor and rerolls a writ into a random writ of the same tier. [L]
  - https://conquestcapped.com/guides/wow-forever/wow-forever-azeroth-commerce-authority-reputation/
- **Multipliers** (checked 2026-12-08 against the build 71309 spell tables and public guides). Two Legacy talents
  change the trade factions, one each; no talent raises both, and no spell in the build multiplies currency 3402.
  - **Diplomat** (spell 1225485, Progression tree, 5 ranks): +2% to all reputation gains per rank, up to +10%. Its
    spell is aura 156 "Mod All Reputation Gained by %", base points 10. [L] It boosts writs, the Notarized Shipping
    Container and probably the Shipping Label quest; crate turn-ins give no reputation, so it does nothing there.
    https://www.wowhead.com/forever/spell=1225485 , https://www.warcrafttavern.com/forever/guides/legacy/
  - **Performance Bonus** (spell 1225456, Professions tree, 3 ranks): each crate turn-in has a 5% chance per rank of
    100% more Favor (up to 15%). Its spell is a dummy aura, base points 15, so the effect is server-side. [L]
    Expected Favor multiplier 1 + 0.05 × rank. https://conquestcapped.com/guides/wow-forever/wow-forever-merchants-favor/
  - The Human racial Diplomacy (+10% rep) is removed in Forever (spell 20599 is not in the build). [L]
  - Bartering (Professions, 2 ranks): -5% gold price at vendors per rank; no rep or Favor effect. [L]
  - One guide lists writ rep with +10% as 82/138/220 for the pre-hotfix 75/125/200; the rounding of half values is unverified. [U] With the 2026-12-08 values, +10% would be 192.5/247.5/330.
  - **Reading the ranks.** Legacy talents are a C_Traits tree. For each tree 1187/1188/1189
    (`Constants.LegacyConsts.LEGACY_TREE_*_ID`): `C_Traits.GetConfigIDByTreeID(tree)`, `C_Traits.GetTreeNodes(tree)`,
    then per node `GetNodeInfo(config, node).activeRank` and `GetEntryInfo` → `GetDefinitionInfo(...).spellID` to find
    the talent. Blizzard's micro menu reads a Legacy rank the same way (Gethe/wow-ui-source, forever branch,
    `Blizzard_MicroMenu/Camelot/MainMenuBarMicroButtonsOverrides.lua`), and Questie reads Diplomat by spell ID. [C]
    for the API; untested in game by this project until the M1 run.
- **Account scope.** Whether Favor and rep are per character or account-wide is not established. Most sources say per character. [U]
- **Favor rewards as a gold source.** Whether Favor vendor rewards (recipes) are BoP or BoE is unknown, so a Favor-to-gold route through resold recipes is unproven. [U]
- **Values may change.** Blizzard said on Nov 19 that it is "taking a hard look" at the trade factions. [C] https://www.warcrafttavern.com/forever/news/blizzard-taking-a-hard-look-at-merchants-favor-factions-in-wow-forever/
- **Observed price levels** (snapshots, realm-specific, for sanity checks only) [U]:
  - Cheapest Favor is about 30–37c per Favor, from Apprentice Fabrics filled with 2 Cured Light Hide. https://outof.games/realms/forever/auctions/waylaid-crates/
  - Cheapest rep is about 6c per rep, from the Expert Dusky Bracers writ (before the 2026-12-08 rep increase). https://forevergoldcraft.com/craftsmans-writs

**Valuation formulas.** All amounts are in copper. Read prices from the same house.
- `fillCost(bundle) = Σ qty_i × unitCost(item_i)`, where:
  - `unitCost = min(depthAwareAHBuy(qty), craftCost)`
  - `craftCost` is computed recursively, for example Copper Modulator → Bolts → Bar → Ore.
- `crateCostPerFavor = (emptyCratePrice + min_b fillCost(b) − silverPayout) / (Favor × favorMultiplier)`
  - Drop `emptyCratePrice` if the user already owns the crate, or count it as opportunity cost at its sale price.
- `writCostPerRep = (writPrice + itemCost × qty − pouchEV) / (rep × repMultiplier)`
- `receiptCostPerRep = (15 × userFavorValue + cheapestEmptyCrate) / (50 × repMultiplier)`
  - `userFavorValue` is either the best current crate cost per Favor or a value the user sets.
- `sealedWritEV(tier)`: the average over that tier's writs of the gold value of rep, compared with the Sealed Writ price. This is how WritCraftsmanAdvisor does it.
- **One-time bonus:** a character's first filled crate is also worth +2,000 rep and +50 Favor. Since the
  2026-12-08 hotfix, You're Hired! (+3,000 rep, +25 Favor, a Sealed Journeyman Writ) and Special Deliveries (+4,000
  rep, +30 Favor, a Sealed Writ of choice) are one-time too.
- `sealedWritEV(tier)` must allow for writs being one-time: an envelope may open into a writ already done (see the
  one-time rule).

---

## 5. Existing addons and reuse options

**The niche is crowded** [C]: more than 30 Forever crate, writ and Favor tools were released within about 3 weeks of launch. The closest to this design:

| Tool | Licence | Notes |
|---|---|---|
| ulkden/waylaid-crate-scanner | GPL-3.0 | Recursive buy-or-craft pricing, order-book walk, own search scan, ranks by gold per Favor. https://github.com/ulkden/waylaid-crate-scanner |
| robertwaltham/Crate-O-Matic | MIT | Crates, writs net of pouch, profit crafting, Quill expected value; Auctionator cache. https://github.com/robertwaltham/Crate-O-Matic |
| KBSWoWForeverAddons/ForeverWritsAndCrates | no licence | Rep planner, routing, gold per Favor and per 100 rep. https://github.com/KBSWoWForeverAddons/ForeverWritsAndCrates |
| Tylesser/CommerceAuthority | MIT | `Learn.lua` records the actual Favor and rep received at turn-in. https://github.com/Tylesser/CommerceAuthority |
| OlathVlos/WritPlanner | GPL-3.0+ | Multi-source price adapter that picks the freshest price. https://github.com/OlathVlos/WritPlanner |
| tylxr59/Waylay (web) | MIT | Built from TSM public data; unified crates, writs, receipts and rep planner. https://github.com/tylxr59/Waylay |
| AidVir/wow-forever-favor (web) | (repo) | Blizzard API feed, hourly; estimates sales from snapshots. https://github.com/AidVir/wow-forever-favor |
| JustBenji/MerchantMaster | All Rights Reserved | Seller tab and a desktop app. **Do not copy.** https://github.com/JustBenji/MerchantMaster |
| CurseForge only: CrateScope, WaylaidMaster, Writs Carlton, others | unknown | Snippets only. [U] https://www.curseforge.com/wow/addons/cratescope |

**Price-source reuse:**
- **Auctionator** [C]: a build runs on Forever (Auctionator 347 seen in ForeverFlip's docs; API v1 validated in game on 2026-11-22). [U] whether that is the official plusmouse release or the fiote fork.
  - Use only the stable `Auctionator.API.v1` functions:
    - `GetAuctionPriceByItemID(callerID, itemID)`
    - `GetAuctionAgeByItemID`
    - `IsAuctionDataExactByItemID`
    - `RegisterForDBUpdate`
    - `CreateShoppingList`
    - `MultiSearch*`
  - Feature-detect and wrap calls in pcall.
  - It returns only a single minimum price, with no depth.
  - Licence is All Rights Reserved: calling the API is fine, copying code is not.
  - Do not use fork-only functions such as `GetPreferredPriceForDBKey`.
  - https://github.com/fiote/AuctionatorForever , https://github.com/footox/GoldFinderForever/blob/develop/odd/validation/2.2.1-ingame.md
- **TSM** [L]: TSM 4.15.7 has been seen in a Forever client, and its AppHelper data includes Forever-EU region sale and historical data.
  - Usage pattern: `TSM_API.GetCustomPriceValue("dbmarket"|"DBMinBuyout", TSM_API.ToItemString(link))`, wrapped in pcall.
  - The region sale data is a useful source for **sales velocity** on the seller side.
  - https://github.com/ErorNya/ForeverFlip , https://github.com/ckpei7ka/WritCrateProfit
- **Others:** GoldScout (`GoldScoutPricesData`) and MarketScribe. [U]
- **Static data reuse:** prefer MIT sources (Warlune catalog, Waylay) or regenerate from the datamine and wago.tools. GPL code would force Forevernomics to be GPL. FWC has no licence, so use it only as a cross-check.

---

## 6. Open questions to verify in game

| # | Question | How to check |
|---|---|---|
| 1 | Are writs and Sealed Writs commodities or item auctions? This decides the search, buy and post code path. | `C_AuctionHouse.GetItemKeyInfo(C_AuctionHouse.MakeItemKey(264011)).isCommodity`; `GetItemCommodityStatus` on a writ in your bags; stack size from `GetItemInfo` |
| 2 | Artisan, blue and Elite sealed-crate Favor and silver; Expert values (not datamined) | Turn crates in and record the `CURRENCY_DISPLAY_UPDATE` delta on 3402 and the money delta |
| 3 | ~~Daily writ rule~~: answered by the 2026-12-08 hotfix (one-time per character; Expert level 20, Artisan 35) | Verify: after turning a writ in, `C_QuestLog.IsQuestFlaggedCompleted` stays true after reset |
| 4 | Artisan Ore bundle: Dark Iron Ore 11370 or 11099 | Read the 248697 tooltip; `GetItemInfo(11099)` |
| 5 | Requirements of 248549 and 275642 (server-side bundles) | Use the items, parse their text and tooltips, and save to SavedVariables |
| 6 | Coin Pouch values (raised by the 2026-12-08 hotfix) | Open pouches 284584–6 and record the money delta |
| 7 | Favor and rep: per character or account-wide; whether Favor vendor rewards are BoE | Currency tab on alts; `C_TooltipInfo.GetMerchantItem` |
| 8 | Faction-only writs (264136, 264139, 264156, 264159) | Try the quests on the other faction |
| 9 | How to identify the current ruleset and house (Alliance, Horde or Neutral) at runtime | Check `GetRealmName()`, `GetNormalizedRealmName()`, `UnitFactionGroup`, and which AH NPC is open (the Neutral house is presumably at goblin AHs [U]) |
| 10 | `SupportsCopperValues()`; whether `ReplicateItems` `buyoutPrice` is per unit or per stack; the real cooldown and empty-result behaviour; listing durations (2/8/24 h [U]) | `/dump`; compare against a known commodity row |
| 11 | SavedVariables cold-start loss on the current build (71139) | Cold restart test |
| 12 | Official Auctionator build or a fork | `C_AddOns.GetAddOnMetadata("Auctionator","Version"/"Author")` |
| 13 | Whether recipes for professions the player lacks can be read | Assume not; bundle a static recipe database |
| 14 | Which items are BoE or tradable among Forever's reworked and new items, for "new item" price discovery | `C_Item.IsBound`; replicate-scan coverage |

---

## 7. Design implications (concrete recommendations)

1. **Packaging.** Ship a plain `Forevernomics.toc` with `## Interface: 16001`. Guard Forever-only code with `WOW_PROJECT_ID == 18`. Use Lua 5.1 with no network calls.
2. **Scope: a general economy core plus a Favor module.** Since the user asked for economy navigation for old and new items, build:
   - a **market core** that stores price snapshots, history and a liquidity estimate for every item seen;
   - on top of it, a **Merchant's Favor module** for crates, writs, receipts and quills.
   This is also the main differentiator: crate-only rankers are saturated, and no tool does price discovery for Forever's reworked items, which have no Classic price history.
3. **Price-provider abstraction.** Providers, in order of preference and freshness:
   - (a) the addon's own order-book searches, which give exact N-unit cost;
   - (b) the addon's own `ReplicateItems` snapshot;
   - (c) Auctionator API v1;
   - (d) TSM `dbmarket`, `DBMinBuyout` and region sale-rate data;
   - (e) vendor price.
   Each price carries its source and age, and stale prices are flagged in the UI.
4. **Scanner.**
   - Hook any `ReplicateItems` call so other addons' scans are reused.
   - Self-trigger a full scan only on user action, with a cooldown of at least 920 s, persisted per account.
   - Poll `GetNumReplicateItems` rather than waiting on the event.
   - Read in paced slices.
   - Run a targeted commodity-search queue for the crate and writ item set (about 30 + 113 + 150 items) at no more than about 100 searches per minute, gated on `IsThrottledMessageSystemReady`.
   - Handle `AUCTION_HOUSE_THROTTLED_MESSAGE_DROPPED`.
5. **Keys.** Store prices as `prices[region][ruleset][house][itemID] = {min, depth[], t, source}`. Do not depend on `GetRealmName()`.
6. **Persistence.** Treat SavedVariables as possibly nil at login. Re-initialise silently and do not crash. Keep scan data compact: summarised minimums plus a short history, not raw scans.
7. **Data layer.**
   - Ship versioned, generated Lua tables for 30 crates, 150 writs, sealed IDs, quests, currency and factions, from MIT sources or the datamine.
   - Let **tooltip-parsed crate bundles** (`C_TooltipInfo.GetBagItem`) and **accepted-quest objectives** override the static tables.
   - Add a **learn-from-turn-in** module that records actual Favor, rep and money deltas, and replaces estimates for Artisan values, Coin Pouches and the writ rep per tier (changed by the 2026-12-08 hotfix).
   - Expose overrides as user settings: Diplomat rank, Performance Bonus, and custom Favor values.
8. **Valuation (buyer view).**
   - Rank crates by gold per Favor. Rank writs, receipts and Sealed Writs by gold per rep.
   - Show a **unified comparison** through the receipt exchange rate, with a user-set gold value per Favor.
   - Cost each bundle separately with the min(AH, craft) recursion and depth-aware buys.
   - Mark one-time Shipping Label value for characters that have not yet filled a crate, and likewise You're Hired! and Special Deliveries.
9. **Writ handling.**
   - De-duplicate by writ, track one-time completion with `IsQuestFlaggedCompleted`, flag writs above the character's level (Expert 20, Artisan 35), and handle the 200-unit Crafted Solid Shot writ.
   - Warn when a bag copy of the hand-in item is bound (`C_Item.IsBound`).
   - Show Sealed Writ expected value and Forger's Quill reroll expected value.
10. **Seller view (the gap in existing tools).** For each house, show what to list:
    - empty crates, valued at what a buyer would pay = (market gold-per-Favor × Favor) − cheapest fill cost;
    - writs, valued at the market gold-per-rep × rep, net of item cost and pouch;
    - Sealed Writs;
    - crafted fill items where the AH price exceeds material cost.
    Show margin against undercut, plus sales velocity from TSM region sale data or from successive snapshots. Never value sealed crates as sellable, because they are soulbound.
11. **Actions.** Buying and posting run only from explicit clicks, because a hardware event is required. Optionally export Auctionator shopping lists through API v1.
12. **Tooltips.** Use `TooltipDataProcessor.AddTooltipPostCall(Enum.TooltipDataType.Item, ...)` to show gold per Favor or per rep and the cheapest fill. Guard against secret values in combat. Do not use `TooltipUtil.SurfaceArgs`.
13. **Resilience to change.** Blizzard is reviewing the factions, so keep every Favor, rep and silver value data-driven and overridable. The 2026-12-08 hotfix changed writ rep, pouch gold and the daily rule server-side with no client data change: `tools/hotfixes.json` records such changes, and `py tools/gen_data.py outdated` reports new builds and upstream changes. Show each value's confidence (datamined, learned, estimated) next to rankings.
14. **Licensing.** Use MIT data and ideas with attribution. Avoid copying GPL code unless Forevernomics adopts GPL. Never copy Auctionator, MerchantMaster or AuctionMasterExtensions code.
15. **Optional later.** A companion web tool or app fed by the Blizzard Game Data API (`dynamic-forever-{region}`) for hourly history. It can only reach the addon through SavedVariables import.
