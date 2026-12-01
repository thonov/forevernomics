# Credits

World of Warcraft and Blizzard Entertainment are trademarks of Blizzard Entertainment, Inc. Forevernomics is not affiliated with or endorsed by Blizzard.

## Data sources

- **Warlune forever-waylaid-addon** (<https://github.com/Warlune/forever-waylaid-addon>). MIT, Copyright (c) 2026 Anthony Dill. Pinned commit `92c6316f`. Used: crates and writs from `data/catalog.json`, and `data/recipes.json` (recipe cross-check).
- **Waylay** (<https://github.com/tylxr59/Waylay>). MIT, Copyright (c) 2026 tylxr. Pinned commit `7336c457`. Used: crates, writs and reward constants. Its data cites Method.gg and Wowhead guides as upstream; our tools never access Wowhead.
- **Hand data** (`tools/hand_data.json`). Sources are listed per section in that file. The vendor-reagent list (`vendorItems`) comes from vendorReagents in `scripts/generate-recipes.mjs` of Warlune forever-waylaid-ledger (<https://github.com/Warlune/forever-waylaid-ledger>, MIT, Copyright (c) 2026 Warlune), plus `vendorPrices` from Crate-O-Matic (<https://github.com/robertwaltham/Crate-O-Matic>, MIT).
- **wago.tools DB2 CSV exports** of the Forever client (<https://wago.tools/db2>), at the build pinned in `tools/sources.json` (`wago.ref`). The data is Blizzard client data. Used: recipes, reagents and vendor prices. Downloaded once per build, within wago.tools' robots.txt (`Allow: /db2/*/csv?`) and llms.txt.

## Code

`tools/gendata/adapters/wago.py` ports the recipe selection logic (exclusion regex and yield rounding) from Warlune forever-waylaid-ledger `scripts/generate-recipes.mjs`, <https://github.com/Warlune/forever-waylaid-ledger>, MIT, Copyright (c) 2026 Warlune. The MIT permission notice below applies.

## Research references

Background research and its sources are in [`docs/research/`](docs/research/).

## MIT permission notice

The MIT-licensed data and code above from Warlune forever-waylaid-addon, Warlune forever-waylaid-ledger and Waylay are used under this notice:

```
Copyright (c) 2026 Anthony Dill
Copyright (c) 2026 tylxr
Copyright (c) 2026 Warlune

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
