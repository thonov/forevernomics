local _, ns = ...

local Init = {}
ns.Init = Init

function Init.Bootstrap()
  local API, Events = ns.API, ns.Events
  ns.State = { ahOpen = false }
  Events.Attach() -- the event frame must exist before any Events.On

  local function onAddonLoaded(_, name)
    if name ~= ns.ADDON_NAME then return end
    ns.VERSION = API.GetAddOnField(ns.ADDON_NAME, "Version") or "dev"
    ns.DB.Load()
    ns.Slash.Register()
    ns.Probe.RegisterCommand()
    Events.Off("ADDON_LOADED", onAddonLoaded)
  end

  Events.On("ADDON_LOADED", onAddonLoaded)
  Events.On("PLAYER_LOGIN", function() ns.DB.CheckCharacter(API.GetPlayerGUID()) end)
  Events.On("PLAYER_LOGOUT", function() ns.DB.Touch() end)
  Events.On("AUCTION_HOUSE_SHOW", function() ns.State.ahOpen = true end)
  Events.On("AUCTION_HOUSE_CLOSED", function() ns.State.ahOpen = false end)
end

ns.Init.Bootstrap()
