-- FakeDevAPI: the test double for dev/!ForevernomicsDev/API.lua. Same function names, state in fake.ctl.state.
local FakeDevAPI = {}

local function copy(t)
  if type(t) ~= "table" then return t end
  local c = {}
  for k, v in pairs(t) do c[k] = v end
  return c
end

-- A constructor, never a module-level table, so no two fakes share any nested table.
local function defaults()
  return {
    now = 1795996800, time = 0,
    db = nil, -- ForevernomicsDevDB as the game loaded it
    identity = { char = "Thon", realm = "Realm", faction = "Horde", build = "1.60.1.71139" },
    helperVersion = "0.1.0", fnVersion = "0.1.0",
    fnLoadedAtStart = false, -- Forevernomics' slash command already registered when the helper loads
    stack = "fake stack", -- what debugstack returns (error handler and Stack)
    money = 0,
    currencies = {}, -- [id] = { name, quantity }
    factions = {}, -- [id] = { name, reaction, standing }
    items = {}, -- [itemID] = bag count
    itemInfo = {}, -- [itemID] = { name, link } once the client has loaded the item
    spells = {}, -- [spellID] = true when known
    location = {}, -- { map, mapName, zone, realZone, subZone }
    invoices = {}, -- GetInvoices() entries (invoice mails only, as GetInboxInvoiceInfo reads them)
    inboxCount = nil, -- mails scanned (default #invoices)
    inboxReadable = nil, -- scanned mails with a readable header (default inboxCount)
    inboxShown = nil, inboxTotal = nil, -- GetInboxNumItems() (default inboxCount; total defaults to shown)
    merchantItems = {}, -- GetMerchantItems() entries
    openRecipes = nil, -- GetOpenRecipes() result
    questTitles = {}, -- [questID] = title once the client knows it
  }
end

local function deepCopy(t)
  if type(t) ~= "table" then return t end
  local c = {}
  for k, v in pairs(t) do c[k] = deepCopy(v) end
  return c
end

function FakeDevAPI.new(state)
  local s = defaults()
  for k, v in pairs(state or {}) do s[k] = v end
  if s.fnLoaded == nil then s.fnLoaded = s.fnLoadedAtStart end

  local handler
  local timers, seq = {}, 0
  local ctl = { state = s, printed = {}, registered = {}, slash = {}, prevErrors = {} }
  local fake = { ctl = ctl }

  -- The game's handler before the helper chained its own: records each message.
  local errorHandler = function(msg) ctl.prevErrors[#ctl.prevErrors + 1] = msg end

  function ctl.fire(event, ...)
    if ctl.registered[event] and handler then handler(event, ...) end
  end

  local function setTime(t)
    local delta = t - s.time
    s.time = t
    s.now = s.now + delta
  end

  function ctl.advance(seconds)
    local target = s.time + seconds
    while true do
      local best, bestIndex
      for i, t in ipairs(timers) do
        if t.at <= target and (not best or t.at < best.at or (t.at == best.at and t.seq < best.seq)) then
          best, bestIndex = t, i
        end
      end
      if not best then break end
      table.remove(timers, bestIndex)
      if best.at > s.time then setTime(best.at) end
      best.fn()
    end
    setTime(target)
  end

  -- Raises a Lua error the way the client does: it calls the current error handler with the message only.
  function ctl.raise(msg) errorHandler(msg) end

  function fake.SetEventHandler(fn) handler = fn end
  function fake.RegisterEvent(e) ctl.registered[e] = true end
  function fake.After(sec, fn)
    seq = seq + 1
    timers[#timers + 1] = { at = s.time + sec, seq = seq, fn = fn }
  end
  function fake.Now() return s.now end
  function fake.LoadDB() return s.db end
  function fake.StoreDB(db) s.db = db end
  function fake.GetIdentity() return copy(s.identity) end
  function fake.GetHelperVersion() return s.helperVersion end
  function fake.GetFnVersion() return s.fnVersion end
  function fake.IsFnLoaded() return s.fnLoaded == true end
  local function safeString(v)
    local ok, text = pcall(tostring, v)
    if ok and type(text) == "string" then return text end
    return "<unprintable>"
  end
  fake.SafeString = safeString
  -- Chains like API.lua: onError (and its arguments) under pcall, then the previous handler, always.
  -- s.blockErrorHandler: seterrorhandler is a no-op (as BugGrabber makes it), the handler is never set.
  local installed
  function fake.InstallErrorHandler(onError)
    if s.blockErrorHandler then return end
    local prev = errorHandler
    errorHandler = function(msg, ...)
      pcall(function() onError(safeString(msg), s.stack) end)
      return prev(msg, ...)
    end
    installed = errorHandler
  end
  function fake.ErrorCaptureActive() return installed ~= nil and errorHandler == installed end
  -- Another addon sets its own error handler (it does not chain).
  function ctl.replaceHandler(fn) errorHandler = fn end
  -- s.bugGrabber: BugGrabber is loaded; ctl.bugGrabbed(err) is its "BugGrabber_BugGrabbed" callback.
  local grabbed = {}
  function fake.HookBugGrabber(fn)
    if not s.bugGrabber then return false end
    grabbed[#grabbed + 1] = fn
    return true
  end
  function ctl.bugGrabbed(err)
    if type(err) ~= "table" then return end
    for _, fn in ipairs(grabbed) do pcall(fn, safeString(err.message), safeString(err.stack or "")) end
  end
  function fake.Stack() return s.stack end
  function fake.ReportError(msg) pcall(errorHandler, msg) end
  function fake.RegisterSlash(fn) ctl.slash.FNDEV = { commands = { "/fnd" }, handler = fn } end
  function fake.Print(text) ctl.printed[#ctl.printed + 1] = text end

  -- Recorder reads: fresh copies, as the game hands out fresh tables.
  function fake.GetMoney() return s.money end
  function fake.GetCurrency(id) return deepCopy(s.currencies[id]) end
  function fake.GetFaction(id) return deepCopy(s.factions[id]) end
  function fake.GetItemCount(id) return s.items[id] or 0 end
  ctl.itemRequests = {}
  function fake.ItemLink(id)
    local info = s.itemInfo[id]
    if info then return info.link, info.name end
    ctl.itemRequests[#ctl.itemRequests + 1] = id
    return nil
  end
  function fake.IsSpellKnown(id) return s.spells[id] == true end
  function fake.QuestTitle(id) return s.questTitles[id] end
  -- state.legacy: [spellID] = rank; nil when the talent data is not readable
  function fake.LegacyRanks(spellIDs)
    if s.legacy == nil then return nil end
    local out = {}
    for _, id in ipairs(spellIDs or {}) do out[id] = s.legacy[id] end
    return out
  end
  function fake.GetAHLocation() return deepCopy(s.location) end
  local postHooks = {}
  -- Like API.lua: a listener is added once, however often it is passed.
  function fake.HookAuctionPosts(fn)
    for _, known in ipairs(postHooks) do
      if known == fn then return end
    end
    postHooks[#postHooks + 1] = fn
  end
  -- An auction post as the game's post-hook sees it: { item, name, qty, unitPrice|buyout }.
  function ctl.post(p)
    for _, fn in ipairs(postHooks) do fn(deepCopy(p)) end
  end
  local function inboxCount() return s.inboxCount or #s.invoices end
  function fake.GetInboxNumItems()
    local shown = s.inboxShown or inboxCount()
    return shown, s.inboxTotal or shown
  end
  function fake.GetInvoices()
    if s.invoices == nil then return nil end
    return deepCopy(s.invoices), inboxCount(), s.inboxReadable or inboxCount()
  end
  function fake.GetMerchantItems() return deepCopy(s.merchantItems) end
  function fake.GetOpenRecipes() return deepCopy(s.openRecipes) end

  -- Actions: s.fnSlash is Forevernomics' slash handler (nil: not loaded); ctl.chat(text) is a chat message.
  local chatListener
  ctl.chatHooks = 0
  -- Like API.lua: hooked once; the first listener stays.
  function fake.HookChat(fn)
    if not chatListener then
      chatListener = fn
      ctl.chatHooks = ctl.chatHooks + 1
    end
    return true
  end
  function ctl.chat(text)
    if chatListener then chatListener(text) end
  end
  -- Like API.lua: a thrown error gives false, message, stack (s.stack).
  function fake.RunFnSlash(args)
    if not s.fnSlash then return false, "Forevernomics is not loaded" end
    local ok, err = xpcall(function() s.fnSlash(args) end, function(msg) return msg end)
    if ok then return true end
    return false, safeString(err), s.stack
  end
  function fake.GetCurrencyName(id) return s.currencies[id] and s.currencies[id].name end
  function fake.GetFactionName(id) return s.factions[id] and s.factions[id].name end
  function fake.CurrencyLink(id) return s.currencies[id] and s.currencies[id].link end

  -- The panel: ctl.panel = { handlers, model, renders, toggles, copies } once created.
  function fake.CreatePanel(handlers)
    local panel = { handlers = handlers, renders = 0, toggles = 0, copies = {} }
    ctl.panel = panel
    local view = {}
    function view:Render(model) panel.model, panel.renders = model, panel.renders + 1 end
    function view:Toggle() panel.toggles = panel.toggles + 1 end
    function view:ShowCopy(text) panel.copies[#panel.copies + 1] = text end
    return view
  end
  -- Clicks button b of row r of the last rendered model.
  function ctl.click(r, b)
    local panel = ctl.panel
    panel.handlers.onClick(panel.model.rows[r].buttons[b])
  end
  -- Clicks footer button i of the last rendered model.
  function ctl.clickFooter(i)
    local panel = ctl.panel
    panel.handlers.onClick(panel.model.footer[i])
  end

  return fake
end

return FakeDevAPI
