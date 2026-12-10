(function () {
  "use strict";
  var me = document.currentScript;
  var area = me.getAttribute("data-area") || "";
  var user = me.getAttribute("data-user") || "";
  var KEY = "sync-roms-user";
  function store(op, value) {
    try { return op === "set" ? localStorage.setItem(KEY, value) : localStorage.getItem(KEY); } catch (e) { return null; }
  }
  if (user) store("set", user);
  else user = store("get") || "";
  if (!/^[a-z0-9][a-z0-9_-]{0,38}$/.test(user)) user = "";
  var nav = document.createElement("nav");
  nav.id = "site-nav";
  nav.setAttribute("aria-label", "Site");
  function link(parent, cls, href, text, id) {
    var a = document.createElement("a");
    a.className = cls;
    a.href = href;
    a.textContent = text;
    if (id && id === area) a.setAttribute("aria-current", "page");
    parent.appendChild(a);
  }
  link(nav, "brand", "/", "sync-roms");
  var links = document.createElement("div");
  links.className = "links";
  link(links, "", user ? "/collections/" + user + "/" : "/", "Collections", "collections");
  link(links, "", user ? "/games/" + user + "/" : "/", "Games", "games");
  link(links, "", user ? "/quests/" + user + "/" : "/", "Quests", "quests");
  link(links, "", "/devices/", "Devices", "devices");
  link(links, "", "/systems/", "Systems", "systems");
  link(links, "", "/pixel/", "Pixel art", "pixel");
  link(links, "", "/zelda/", "Zelda art", "zelda");
  nav.appendChild(links);
  if (user) link(nav, "user", "/", user);
  me.parentNode.insertBefore(nav, me);
})();
