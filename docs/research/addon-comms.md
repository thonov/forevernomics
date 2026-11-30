> Research snapshot from 2026-11-30, produced while designing forevernomics. Where it differs from [`../design.md`](../design.md), the design wins (for example, the design uses targeted searches only and no full `ReplicateItems` scan).

# Skeptical review: can forevernomics share prices over addon messages on WoW: Forever?

**Sources checked.**
- **Blizzard's code:** the `forever` branch of Gethe/wow-ui-source, read from a local clone. Its HEAD is `d9c22e32` ("1.60.1 (71139)", 2026-11-25), and `git ls-remote` confirmed that is still the tip today.
  - The local copies of ChatInfo-, ChatConstants- and BattleNetDocumentation.lua are byte-identical to that commit (checked with `cmp`).
  - Link base used below: `B = https://github.com/Gethe/wow-ui-source/blob/d9c22e32cb240afb82bb2ecefbb78ef935333f59/Interface/AddOns/`
- **Addon code** at the commits the earlier reports linked.
- **GuildOS issue #466** on github.com.
- **Not reachable:** warcraft.wiki.gg from this session.

## 1. What I re-checked

### Re-checked against Blizzard's code and holds (CONFIRMED)

- **SendAddonMessage exists on Forever.**
  - `C_ChatInfo.SendAddonMessage(prefix, message, chatType?, target?)` refuses secret values as arguments (`SecretArguments="NotAllowed"`).
  - The chat type is a free string that "defaults to SLASH_CMD_PARTY". The target "only applies for targeted channels".
  - Source: B/Blizzard_APIDocumentationGenerated/ChatInfoDocumentation.lua#L516-L528
- **The send result codes are all present.** Codes 0–12 exist, including AddonMessageThrottle 3, InvalidChannel 7, ChannelThrottle 8, GeneralError 9, NotInGuild 10, AddOnMessageLockdown 11 and TargetOffline 12. Source: B/Blizzard_APIDocumentationGenerated/ChatConstantsDocumentation.lua#L147-L166
  - These codes imply that GUILD, group, CHANNEL and WHISPER are recognised kinds of target. They do not prove the server delivers on each one.
- **Received addon messages stay readable during lockdown.**
  - `CHAT_MSG_ADDON` (#L801-L817) has no `SecretInChatMessagingLockdown` flag. `CHAT_MSG_CHANNEL` does (#L1170-L1173), and so do 49 other entries.
  - So received addon messages are not hidden as secret values during chat lockdown. Whether they are still delivered then is a separate question and is not documented.
- **The 12.x-style restriction system is on Forever.** `Enum.AddOnRestrictionType` lists Combat, Encounter, ChallengeMode, PvPMatch, Map and Chat ("addon chat communications are restricted"). Source: B/Blizzard_APIDocumentationGenerated/RestrictedActionsConstantsDocumentation.lua#L26-L31
- **Cross-faction parties.** `C_PartyInfo.CanFormCrossFactionParties` and `IsCrossFactionParty` exist (PartyInfoDocumentation.lua#L26, #L387). Communities have `isCrossFaction` fields (ClubDocumentation.lua#L137).
  - That an API exists does not prove the feature is switched on for Forever.
- **Battle.net addon data.** `C_BattleNet.SendGameData` (`SecretArguments="AllowedWhenUntainted"`) and `BN_CHAT_MSG_ADDON` exist. Source: B/Blizzard_APIDocumentationGenerated/BattleNetDocumentation.lua#L334
- **Ace3 limits.** AceComm caps a message at 255 bytes ("I tested. Char 256+ get silently truncated", 2011) and a prefix at 16 characters. ChatThrottleLib uses MAX_CPS 800 and BURST 4000.
  - https://github.com/WoWUIDev/Ace3/blob/master/AceComm-3.0/AceComm-3.0.lua (L61, L95)
  - https://github.com/WoWUIDev/Ace3/blob/master/AceComm-3.0/ChatThrottleLib.lua (L60-L63)
  - These are retail measurements, not Forever measurements.

### Refuted or weakened

1. **`AreOutgoingAddonChatMessagesRestricted()` is not the general gate for addon messages.**
   - Its own doc says "(tournament realms allow it)" (ChatInfoDocumentation.lua#L13). That implies it returns *restricted* on normal realms.
   - The Mainline game file loads CooldownBroadcaster only when that check returns false (B/Blizzard_Game/Mainline/EventImplementation.lua#L921). CooldownBroadcaster's toc says it is "maintained by esports … for commentator clients for use during MDI" (B/Blizzard_CooldownBroadcaster/Blizzard_CooldownBroadcaster.toc).
   - Do not gate price sync on this function.
2. **CooldownBroadcaster's numbers are weak evidence for Forever's normal limits.**
   - The numbers are real: 250 bytes, and a token bucket of 10 refilling at 1/s (Blizzard_CooldownBroadcaster.lua L8; MessageQueue.lua L3-4).
   - But that code sends through `C_Commentator.SendAddonMessage` on tournament realms. It is not evidence of the limits for normal `C_ChatInfo` traffic on Forever.
   - It is also unclear whether Forever (game type "camelot") loads the Mainline file at all. Blizzard_Game.toc loads `[Family]\EventImplementation.lua` plus a `Camelot\` file, and the Camelot file has no such call (B/Blizzard_Game/Blizzard_Game.toc; B/Blizzard_Game/Camelot/EventImplementation.lua).
3. **"Forever refuses addon messages on custom channels" is too strong. The field evidence conflicts.**
   - **GuildOS #466:** a player reported "That operation is not permitted in this channel." and "The number of messages that can be sent to this channel is limited...". The likely cause was timer-driven sends, but this was not confirmed. The fix is marked "Not checked in game".
     - https://github.com/danielcosta42/guildos/issues/466
     - https://github.com/danielcosta42/guildos/blob/285925330fe27bdd243b8e63f6cefaacfbe993ff/Core/Compat.lua (L3394-3420)
   - **Blackthornes:** a probe on 2026-10-20 found that addons *can* join a channel and send to it, but it "throttles hard (≈8 at once; one every 0.5 s too fast)". The refusal line appeared in a player's chat on 2026-11-09.
     - https://github.com/Blackthornes/Blackthornes_Tradeskills/blob/ddedae094f48abf17fad2544a322cf56fcd4da30/Logic/RealmPrices.lua#L10-L33
   - **AuctionHouse Forever:** in a two-player test, CHANNEL traffic did come back. The player "heard 1 from Visadrix-Fizzlesticks", which was his own message echoed.
     - https://github.com/severd8/auctionhouseforever/blob/193ebde6d4d0dc9dce88dfa788f60681c410f9ec/DEVNOTES.md#L103
   - **Conclusion:** sending to a custom channel works at least sometimes. Refusals and a tight per-channel limit are real risks. Nobody has shown whether sends from a timer fail where sends from a keypress succeed.
4. **"Sender arrives as Name-Realm" is contested.**
   - AuctionHouse Forever saw "Name-Realm" (DEVNOTES#L103 above).
   - Blackthornes says Forever lets characters share a first name. It says a whisper needs "first and last name together" and that addon senders read "Ana Smith", with no realm. It reports that a whisper to the first name alone "found nobody" (2026-10-07).
     - https://github.com/Blackthornes/Blackthornes_Tradeskills/blob/ddedae094f48abf17fad2544a322cf56fcd4da30/Core/Comm.lua#L141-L144
   - The two reports cannot both be fully right, so whisper targeting and sender identity need an in-game test.
5. **Throttle numbers are still not from Blizzard.**
   - The figure "10 per prefix, then 1/s" comes from a comment in ForeverFlip, which says 0.3 s spacing lost 2 of 3 parts. It is not a primary source.
     - https://github.com/ErorNya/ForeverFlip/blob/e9d7e969f1e57df70876a9698a5ec4c7b57fff8b/ForeverFlip/Modules/Share.lua#L36-L40
   - The whisper figure (about 30 per minute triggers "You are doing that too fast", counting chat whispers and addon whispers together) comes from one addon's notes.
     - https://github.com/danielcosta42/guildos/blob/285925330fe27bdd243b8e63f6cefaacfbe993ff/Core/WhisperQueue.lua#L1-L14
   - GuildOS also saw GeneralError (9) on GUILD sends just after a loading screen (Compat.lua around L2880-2906, link above). That report also implies GUILD sends work at other times.

### Still uncertain (no primary source)
- What triggers Chat lockdown on Forever.
- Whether custom channels or whispers reach across factions.
  - AuctionHouse Forever thinks channels "may be shared across factions" and filters messages by faction letter (DEVNOTES#L98).
  - Blackthornes uses separate per-side channels `BTSPrices{A,H,N}`.
- Whether the ruleset/realm string is stable enough to use as a house key.

## 2. Verdicts

| Route | Verdict | Why |
|---|---|---|
| **(a) Guild** | **FEASIBLE WITH LIMITS** (best first route) | The API supports it (`NotInGuild` result). Prior art on Forever uses it: Blackthornes GuildPrices is on by default ([GuildPrices.lua](https://github.com/Blackthornes/Blackthornes_Tradeskills/blob/ddedae094f48abf17fad2544a322cf56fcd4da30/Logic/GuildPrices.lua)), and GuildOS's report of GUILD errors right after a loading screen implies GUILD sends work at other times. **Limits:** 255 bytes per message; roughly 1 msg/s per prefix (UNCERTAIN); hold sends for several seconds after a loading screen; pause during lockdown; you only reach your own guild (guilds are probably single-faction; cross-faction guilds on Forever are UNCERTAIN). |
| **(b) Party/raid** | **FEASIBLE WITH LIMITS** | Same API (`NotInGroup` result) and the same prior art (ForeverFlip, WaylaidForever). The audience is small and short-lived. The cross-faction party API exists, but whether it is enabled is UNCERTAIN. Not worth building first. |
| **(c) Public custom channel** | **FEASIBLE WITH LIMITS, high risk; not for v1** | Joining and sending works at least sometimes (Blackthornes probe; the AuctionHouse Forever echo). But the server throttles per channel hard and has refused sends, and refusals print visible lines in the player's chat (GuildOS #466, Blackthornes). Whether timer-driven sends are refused is unproven. Cross-faction and Neutral reach are unknown. Each channel uses one of the player's 10 channel slots. |
| **(d) Whisper between friends** | **FEASIBLE WITH LIMITS** | Target-required/offline result codes exist. Two open questions: whether the target must be "First Surname" or "Name-Realm" (conflicting reports), and a whisper throttle of about 30/min shared with chat (one addon's report). Fine for one friend at a time, in request/reply form. Cross-faction whispers are UNCERTAIN. `C_BattleNet.SendGameData` to Battle.net friends exists in the API, but it is untested on Forever. |

**Size check (estimate, not measured).** About 300 items at roughly 20 items per message is about 15 messages, so a full sync takes about 15–25 s at 1 msg/s. That is the same figure the design report simulated. It is feasible on GUILD; on a public channel it is borderline.

## 3. Recommended protocol sketch
- **Prefix.** One prefix, `FvrNmx` (16 characters or fewer). Register it once and check `Enum.RegisterAddonMessagePrefixResult`.
- **Message types**, each carrying a version, a house tag (A/H/N plus ruleset) and a scan time:
  - `H|v|addonVer|house|newestScan|count`: hello, which also serves as the version check.
  - `Q|v|house|since`: a request for anything newer.
  - `P|v|house|scanT|seq/tot|id36:price36[:qty36];…`: a batch of prices, at most 240 bytes, readable on its own.
- **Transport:**
  - v1 is GUILD only.
  - Later: PARTY/RAID, then WHISPER to named friends.
  - A CHANNEL option only after an in-game probe passes on that build.
- **Pacing:**
  - A burst of at most 5 messages, then 1/s.
  - On result 3 or 8, re-queue and back off.
  - On result 11, or while `C_ChatInfo.InChatMessagingLockdown()` or `C_RestrictedActions.IsAddOnRestrictionActive(Enum.AddOnRestrictionType.Chat)` is true, pause.
  - On result 9, hold sends for about 8 s after a loading screen and then retry once.
  - Never gate on `AreOutgoingAddonChatMessagesRestricted()`.
  - Whispers: at most 15/min.
- **When to send:**
  - A hello 30–60 s after login, with jitter, then at most every 15 minutes, plus one after your own scan.
  - When asked, one holder answers after a random 1–4 s wait. Everyone else stays silent once they hear an answer.
- **Trust:**
  - Sync is opt-in.
  - Only your own first-hand scans are sent; nothing is relayed.
  - Accept only item IDs from the shipped list, and only finite positive integers.
  - Drop data older than 7 days or more than 10 minutes in the future.
  - Keep peer prices in a separate table, show their age, and never let them override a fresh scan of your own.
  - Apply a sanity band against your own 7-day median.
  - Never merge across house tags.

## 4. Unknowns to test in game (two accounts, same faction and cross-faction)
1. **GUILD.** Deliver 20 messages at 0.3 s, 0.5 s and 1 s spacing, and log the result codes to get the real burst and refill rate.
2. **Sender identity.** What `sender` in `CHAT_MSG_ADDON` actually looks like ("Name-Realm" or "First Surname"), and which form works as a WHISPER target.
3. **Custom channels.**
   - Does `JoinTemporaryChannel` work from a timer as well as from a keypress?
   - Compare sends from a keypress with sends from a timer.
   - Does a refusal print a chat line, and which event carries it?
   - The per-channel limit.
4. **Cross-faction.**
   - Can an Alliance player and a Horde player in the same custom channel receive each other's addon messages?
   - Do cross-faction whispers work, and can the two form a cross-faction party?
   - This decides whether the Neutral house can be shared across factions.
5. **Chat lockdown.** When `InChatMessagingLockdown()` turns true on Forever (combat? instances?), and whether `CHAT_MSG_ADDON` still arrives during it.
6. **House key.** What `GetRealmName()` returns, and a stable ruleset identifier to tag houses with.
7. **Battle.net friends.** Whether `C_BattleNet.SendGameData` delivers between Forever clients.
