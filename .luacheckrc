codes = true
max_line_length = 120
exclude_files = { ".lua/**", ".luarocks/**", ".install/**", "lua_modules/**", ".venv/**", "tools/tests/fixtures/devwatch/**",
                  "dev/!ForevernomicsDev/Checklist.lua" }
ignore = { "212/self", "21[12]/_.*" }

-- Pure layers: luacheck's built-in lua51 std, which carries the 5.1 field lists of string/table/
-- math/coroutine (so table.unpack is warning 143), minus everything the pure rule forbids.
-- not_globals applies to every file; sections below add names back. Never shrink this list.
std = "lua51"
not_globals = {
  "print", "io", "os", "require", "module", "package", "loadfile", "dofile", "debug", "loadstring",
  "load", "getfenv", "setfenv", "collectgarbage", "gcinfo", "newproxy", "_G", "_VERSION",
}

-- Core/API.lua is the only file that touches game globals (design §7 "Game access").
files["Core/API.lua"] = {
  read_globals = {
    "AUCTION_DURATION_ONE", "AUCTION_DURATION_TWO", "AUCTION_DURATION_THREE", "Auctionator",
    "C_AddOns", "C_AuctionHouse", "C_CurrencyInfo", "C_DateAndTime", "C_EventUtils", "C_GameRules", "C_Item",
    "C_Map", "C_PlayerInfo", "C_PvP", "C_QuestLog", "C_Reputation", "C_SpellBook", "C_Timer",
    "C_TooltipInfo", "CreateFrame", "DEFAULT_CHAT_FRAME", "Enum", "GetBuildInfo",
    "GetCurrentRegion", "GetCurrentRegionName", "GetNormalizedRealmName", "GetRealmID",
    "GetRealmName", "GetRealZoneText", "GetServerTime", "GetSubZoneText", "GetTime", "GetZoneText",
    "TSM_API", "UnitFactionGroup", "UnitGUID", "UnitName", "WOW_PROJECT_CAMELOT", "WOW_PROJECT_ID",
    "date", "geterrorhandler", "issecretvalue",
  },
  globals = { "_G", "ForevernomicsDB", "ForevernomicsChar", "SlashCmdList" },
}
-- dev/!ForevernomicsDev/API.lua is the only helper file that touches game globals; the others stay pure.
files["dev/!ForevernomicsDev/API.lua"] = {
  read_globals = {
    "BugGrabber", "C_AddOns", "C_AuctionHouse", "C_CurrencyInfo", "C_Item", "C_Map", "C_MerchantFrame",
    "C_QuestLog", "C_Reputation", "C_SpellBook", "C_Timer", "C_TradeSkillUI", "C_Traits", "CreateFrame", "DEFAULT_CHAT_FRAME",
    "Enum", "GetBuildInfo",
    "GetInboxHeaderInfo", "GetInboxInvoiceInfo", "GetInboxNumItems", "GetMerchantItemID",
    "GetMerchantNumItems", "GetMoney", "GetRealmName", "GetRealZoneText", "GetServerTime", "GetSubZoneText",
    "GetZoneText", "UIParent", "UnitFactionGroup", "UnitName", "debugstack", "geterrorhandler", "hooksecurefunc",
    "issecretvalue", "seterrorhandler", "GameTooltip", "SetItemRef",
    SlashCmdList = { fields = { FNDEV = { read_only = false } }, other_fields = true },
  },
  globals = { "ForevernomicsDevDB", "SLASH_FNDEV1", "UISpecialFrames" },
}
files["Data/**/*.lua"] = { max_line_length = false }
-- Specs and helpers run under plain Lua 5.1 + busted, so they get back what not_globals removed.
files["tests/**/*.lua"] = {
  std = "lua51+busted", max_line_length = false,
  read_globals = { "print", "io", "os", "require", "package", "loadstring", "load", "getfenv", "setfenv",
                   "_G", "_VERSION" },
}
