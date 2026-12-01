# Forevernomics

Forevernomics is an addon for **World of Warcraft: Forever** that helps players navigate the economy for old and new items. Version 1 focuses on the Merchant's Favor trade system: it scans the Auction House for Waylaid Crates, Craftsman's Writs and everything needed to complete them, prices each item as the cheaper of buying or crafting it, and ranks crates by gold per Merchant's Favor and writs by gold per reputation point, for both buyers and sellers.

## Status

Pre-alpha: M0 skeleton. No AH features yet.

## Install (development)

Junction the repo folder into the Forever client's `Interface\AddOns\Forevernomics`:

```powershell
New-Item -ItemType Junction -Path "<Forever client>\Interface\AddOns\Forevernomics" -Target <repo>
```

If the client is on another machine, copy the folder instead. The AddOns folder must be named exactly `Forevernomics`, because the folder name is the addon's ID.

## Commands

- `/fn`
- `/fn help`
- `/fn version`
- `/fn probe [ah | quest <ids> | item <id>]`

## Development

```powershell
luacheck .
busted -o plainTerminal
py -m pytest tools -q
py tools\check_toc.py
```

For the toolchain setup, see [the M0 plan](docs/superpowers/plans/2026-11-30-m0-skeleton.md).

## Design

See [`docs/design.md`](docs/design.md).

## Licence

MIT. See [`LICENSE`](LICENSE) and [`CREDITS.md`](CREDITS.md).
