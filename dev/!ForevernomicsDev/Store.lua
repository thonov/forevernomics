local _, ns = ...

-- ForevernomicsDevDB: the record and error ring buffers (Helper record contract). Lists are built only
-- with t[#t + 1] = v and trimmed only with table.remove, so the game saves them as positional lists.
local Store = {}
ns.Store = Store

Store.SCHEMA = 1
Store.MAX_RECORDS = 2000
Store.MAX_ERRORS = 200
Store.INVOICE_KEEP = 31 * 24 * 3600 -- seconds a seen invoice key is kept (mail expires after 30 days)

local session -- GetServerTime() at the helper's ADDON_LOADED
local recordSeq, errorSeq = 0, 0
local pending = {} -- errors raised before Attach, in order

local function push(list, value, cap)
  list[#list + 1] = value
  while #list > cap do table.remove(list, 1) end
end

local function storeError(e)
  local db = Store.db
  for _, existing in ipairs(db.errors) do
    if existing.session == session and existing.msg == e.msg and existing.stack == e.stack then
      existing.count = (existing.count or 1) + e.count
      return existing
    end
  end
  errorSeq = errorSeq + 1
  local entry = {
    id = session .. "-e" .. errorSeq, session = session, t = e.t, build = e.build, msg = e.msg,
    stack = e.stack, count = e.count, fnVersion = e.fnVersion, helper = e.helper,
  }
  push(db.errors, entry, Store.MAX_ERRORS)
  return entry
end

function Store.Attach(db)
  if type(db) ~= "table" or db.schema ~= Store.SCHEMA then
    db = { schema = Store.SCHEMA, records = {}, errors = {} }
  end
  if type(db.records) ~= "table" then db.records = {} end
  if type(db.errors) ~= "table" then db.errors = {} end
  Store.db = db
  -- Unique within the db, so two loads in one server second never share record ids.
  session = ns.API.Now() or 0
  for _, list in ipairs({ db.records, db.errors }) do
    for _, entry in ipairs(list) do
      if type(entry) == "table" and type(entry.session) == "number" and entry.session >= session then
        session = entry.session + 1
      end
    end
  end
  recordSeq, errorSeq = 0, 0
  Store.PruneInvoices()
  local queued = pending
  pending = {}
  for _, e in ipairs(queued) do storeError(e) end
  return db
end

function Store.Session()
  return session
end

function Store.Add(kind, data)
  local db = Store.db
  if not db then return nil end
  local API = ns.API
  local who = API.GetIdentity() or {}
  recordSeq = recordSeq + 1
  local record = {
    id = session .. "-" .. recordSeq, session = session, kind = kind, t = API.Now(),
    char = who.char, realm = who.realm, faction = who.faction, build = who.build, data = data,
  }
  push(db.records, record, Store.MAX_RECORDS)
  return record
end

function Store.AddError(msg, stack)
  local API = ns.API
  local e = {
    t = API.Now(), build = (API.GetIdentity() or {}).build, msg = tostring(msg), stack = tostring(stack or ""),
    count = 1, fnVersion = API.GetFnVersion(), helper = API.GetHelperVersion(),
  }
  if not Store.db then
    -- Before ADDON_LOADED the saved table is not loaded yet; keep the error until Attach.
    for _, p in ipairs(pending) do
      if p.msg == e.msg and p.stack == e.stack then
        p.count = p.count + 1
        return
      end
    end
    push(pending, e, Store.MAX_ERRORS)
    return
  end
  return storeError(e)
end

-- Since(session) -> records, errors: new lists of the entries from that session on.
function Store.Since(from)
  local records, errors = {}, {}
  if not Store.db or from == nil then return records, errors end
  for _, r in ipairs(Store.db.records) do
    if type(r.session) == "number" and r.session >= from then records[#records + 1] = r end
  end
  for _, e in ipairs(Store.db.errors) do
    if type(e.session) == "number" and e.session >= from then errors[#errors + 1] = e end
  end
  return records, errors
end

-- Seen invoices: db.seenInvoices[<char>-<realm>][key] = t (a map, outside the record and error contracts),
-- so an invoice mail still in the inbox after a /reload is not recorded again.
-- "<char>-<realm>", or nil while either is unknown (then no invoice is recorded).
function Store.InvoiceOwner()
  local who = ns.API.GetIdentity() or {}
  if who.char == nil or who.realm == nil then return nil end
  return tostring(who.char) .. "-" .. tostring(who.realm)
end

function Store.InvoiceSeen(owner, key)
  local db = Store.db
  local seen = db and type(db.seenInvoices) == "table" and db.seenInvoices[owner]
  return type(seen) == "table" and seen[key] ~= nil
end

function Store.MarkInvoice(owner, key)
  local db = Store.db
  if not db then return end
  if type(db.seenInvoices) ~= "table" then db.seenInvoices = {} end
  if type(db.seenInvoices[owner]) ~= "table" then db.seenInvoices[owner] = {} end
  db.seenInvoices[owner][key] = ns.API.Now() or 0
end

-- Forgets owner's seen keys that are not in present (a set of keys), so the key of a taken mail is free
-- for a later identical sale. Callers pass only a complete inbox scan.
function Store.ForgetInvoices(owner, present)
  local db = Store.db
  local seen = db and type(db.seenInvoices) == "table" and db.seenInvoices[owner]
  if type(seen) ~= "table" then return end
  for key in pairs(seen) do
    if not present[key] then seen[key] = nil end
  end
  if next(seen) == nil then db.seenInvoices[owner] = nil end
end

-- Drops seen invoice keys older than INVOICE_KEEP (and owners left with none); runs at Attach.
function Store.PruneInvoices()
  local db, now = Store.db, ns.API.Now()
  if not db or type(db.seenInvoices) ~= "table" or not now then return end
  for owner, keys in pairs(db.seenInvoices) do
    if type(keys) == "table" then
      for key, t in pairs(keys) do
        if type(t) ~= "number" or now - t > Store.INVOICE_KEEP then keys[key] = nil end
      end
    end
    if type(keys) ~= "table" or next(keys) == nil then db.seenInvoices[owner] = nil end
  end
end
