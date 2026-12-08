(function () {
  "use strict";
  var data = JSON.parse(document.getElementById("page-data").textContent);
  var sprites = data.sprites || {};
  var systems = data.systems || [];
  var devices = data.devices || [];
  var types = data.types || [];
  var summary = data.summary || {};
  var quests = data.quests || [];
  var totals = data.games || [];

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function dash() { return el("span", "dash", "—"); }
  function num(value) { return typeof value === "number" && isFinite(value); }
  function count(n, word) { return n.toLocaleString() + " " + word + (n === 1 ? "" : "s"); }
  // Seconds as "1h 5m", "12m", "45s".
  function duration(seconds) {
    if (!num(seconds)) return "—";
    var s = Math.max(0, Math.round(seconds));
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), rest = s % 60;
    if (h) return h.toLocaleString() + "h" + (m ? " " + m + "m" : "");
    if (m) return m + "m" + (rest ? " " + rest + "s" : "");
    return rest + "s";
  }
  function day(at) {
    return num(at) ? new Date(at * 1000).toLocaleDateString(undefined, {year: "numeric", month: "short", day: "numeric"}) : "—";
  }
  function moment(at) { return num(at) ? new Date(at * 1000).toLocaleString() : ""; }
  function typeName(i) { return (types[i] || [])[1] || "Quest"; }
  function systemName(i) { return (systems[i] || [])[1] || ""; }
  function deviceName(i) { return (devices[i] || [])[1] || ""; }
  function questTitle(q) { return q.t || typeName(q.ty); }
  // A quest's target: a number of seconds, or an object such as {"count": 3, "per_game_s": 600}; any other key is
  // shown as it is (keys ending in _s as a time).
  function goal(target) {
    if (num(target)) return "Goal: " + duration(target);
    if (!target || typeof target !== "object" || Array.isArray(target)) return "";
    var parts = [];
    if (num(target.count) && num(target.per_game_s)) {
      parts.push(count(target.count, "game") + " × " + duration(target.per_game_s));
    }
    Object.keys(target).forEach(function (key) {
      var value = target[key];
      if (!num(value) || (num(target.count) && num(target.per_game_s) && (key === "count" || key === "per_game_s"))) return;
      var label = key.replace(/_s$/, "").replace(/_/g, " ");
      parts.push(label + " " + (/_s$/.test(key) ? duration(value) : value.toLocaleString()));
    });
    return parts.length ? "Goal: " + parts.join(", ") : "";
  }

  var home = document.getElementById("home");
  if (!document.getElementById("site-nav")) {
    [["collections_page", "← Collections"], ["games_page", "← Games"]].forEach(function (link) {
      if (typeof data[link[0]] !== "string") return;
      var a = el("a", "", link[1]);
      a.href = data[link[0]];
      home.appendChild(a);
    });
  }
  var credit = document.getElementById("credit");
  if (data.credit && data.credit.text && data.credit.url) {
    var creditLink = el("a", "", data.credit.text);
    creditLink.href = data.credit.url;
    creditLink.rel = "noopener";
    credit.appendChild(creditLink);
    credit.hidden = false;
  }

  // The tooltip and the box art picture live on the body, so no cell can clip them.
  var tip = el("div", "tip");
  tip.hidden = true;
  document.body.appendChild(tip);
  function tipOf(event) { return event.target.closest ? event.target.closest("[data-tip]") : null; }
  function showTip(event) {
    var target = tipOf(event);
    if (!target) return;
    tip.textContent = target.getAttribute("data-tip");
    tip.hidden = false;
    var box = target.getBoundingClientRect(), width = tip.offsetWidth, height = tip.offsetHeight;
    var left = Math.max(8, Math.min(box.left + box.width / 2 - width / 2, window.innerWidth - width - 8));
    var top = box.top - height - 6 < 8 ? box.bottom + 6 : box.top - height - 6;
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }
  function hideTip(event) { if (tipOf(event)) tip.hidden = true; }
  document.addEventListener("mouseover", showTip);
  document.addEventListener("mouseout", hideTip);
  document.addEventListener("focusin", showTip);
  document.addEventListener("focusout", hideTip);

  var artPop = el("div", "art-pop");
  var artImg = document.createElement("img");
  artImg.alt = "";
  var artCap = el("div", "cap");
  artPop.appendChild(artImg);
  artPop.appendChild(artCap);
  artPop.hidden = true;
  document.body.appendChild(artPop);
  var artFor = null;
  function placeArt() {
    if (!artFor) return;
    var box = artFor.getBoundingClientRect(), width = artPop.offsetWidth, height = artPop.offsetHeight;
    var left = box.right + 8 + width > window.innerWidth - 8 ? box.left - 8 - width : box.right + 8;
    var top = box.top + box.height / 2 - height / 2;
    artPop.style.left = Math.max(8, left) + "px";
    artPop.style.top = Math.max(8, Math.min(top, window.innerHeight - height - 8)) + "px";
  }
  artImg.addEventListener("load", function () {
    artImg.style.visibility = "";
    placeArt();
  });
  function showArt(target, game) {
    artFor = target;
    artImg.style.visibility = "hidden";
    artImg.src = game.img.l;
    artCap.textContent = game.t;
    artPop.hidden = false;
    placeArt();
  }
  function hidePops() { artPop.hidden = true; artFor = null; tip.hidden = true; }
  // A game with no picture gets a title card: its initials on a colour picked from its system's id, over the system's
  // Pixel console sprite (data.sprites, one data: URI per system).
  function systemHue(system) {
    var h = 0;
    for (var i = 0; i < system.length; i++) h = (h * 31 + system.charCodeAt(i)) >>> 0;
    return h % 360;
  }
  // A title's last word as a sequel number: 1 to 20 in digits or Roman numerals (I, V and X), as digits; a lone X
  // stays X (Mega Man X, Final Fantasy X). "" for any other word.
  function sequel(word) {
    if (word === "X") return "X";
    var n = /^\d{1,2}$/.test(word) ? parseInt(word, 10) : 0;
    var roman = /^(X{0,2})(IX|IV|V?I{0,3})$/.exec(word);
    if (!n && roman && word) {
      n = roman[1].length * 10 + {"": 0, I: 1, II: 2, III: 3, IV: 4, V: 5, VI: 6, VII: 7, VIII: 8, IX: 9}[roman[2]];
    }
    return n >= 1 && n <= 20 ? String(n) : "";
  }
  // Up to two initials of the main title (before a " - ", ": ", "(" or "["; a leading The, A or An skipped), then its
  // sequel number when its last word is one: Wizardry VI - Bane of the Cosmic Forge is W6, Final Fantasy VII FF7.
  function initials(title) {
    function words(text) {
      return text.split(/[\s\-\u2013\u2014:_\/.,!?&+]+/).filter(function (w) { return /[\p{L}\p{N}]/u.test(w); });
    }
    var main = words(String(title).split(/\s[-\u2013\u2014]\s|:\s|[(\[]/)[0]);
    if (!main.length) main = words(String(title));  // a title that is all brackets
    if (main.length > 1 && /^(the|a|an)$/i.test(main[0])) main.shift();
    var number = main.length > 1 ? sequel(main[main.length - 1]) : "";
    if (number) main.pop();
    var letters = main.slice(0, 2).map(function (w) { return w.match(/[\p{L}\p{N}]/u)[0]; }).join("").toUpperCase();
    return (letters + number) || "?";
  }
  function titleCard(title, system) {
    var card = el("span", "thumb card");
    card.style.setProperty("--hue", systemHue(system || ""));
    card.setAttribute("role", "img");
    card.setAttribute("aria-label", "No box art for " + title);
    var text = initials(title);
    card.appendChild(el("span", text.length > 2 ? "card-initials c" + Math.min(text.length, 4) : "card-initials", text));
    if (sprites[system]) {
      var sprite = document.createElement("img");
      sprite.className = "card-sprite";
      sprite.alt = "";
      sprite.src = sprites[system];
      card.appendChild(sprite);
    }
    return card;
  }

  function thumbFor(item) {
    var title = item.t || typeName(item.ty);
    if (!item.img) return titleCard(title, (systems[item.s] || [])[0]);
    var thumb = el("span", "thumb");
    var small = document.createElement("img");
    small.loading = "lazy";
    small.alt = "";
    small.src = item.img.s;
    thumb.appendChild(small);
    thumb.tabIndex = 0;
    thumb.setAttribute("aria-label", "Box art of " + title);
    var game = {t: title, img: item.img};
    thumb.addEventListener("mouseenter", function () { showArt(thumb, game); });
    thumb.addEventListener("mouseleave", hidePops);
    thumb.addEventListener("focus", function () { showArt(thumb, game); });
    thumb.addEventListener("blur", hidePops);
    thumb.addEventListener("click", function () { showArt(thumb, game); });
    return thumb;
  }

  // The summary strip: every quest, whatever the filters.
  function stat(label, value, sub) {
    var box = el("div", "stat");
    box.appendChild(el("div", "label", label));
    box.appendChild(el("div", "value", value));
    if (sub) box.appendChild(el("div", "sub", sub));
    return box;
  }
  function breakdown(rows, name) {
    return rows.map(function (r, i) { return {name: name(i), n: (r || [])[0] || 0, sec: (r || [])[1] || 0}; })
      .filter(function (r) { return r.n; })
      .sort(function (a, b) { return b.n - a.n || a.name.localeCompare(b.name); });
  }
  var byType = breakdown(summary.types || [], typeName);
  var byDevice = breakdown(summary.devices || [], deviceName);
  function list(rows) { return rows.map(function (r) { return r.name + " " + r.n.toLocaleString(); }).join(" · "); }
  var strip = document.getElementById("summary");
  strip.appendChild(stat("Quests done", (summary.done || 0).toLocaleString()));
  var summed = stat("Time credited", duration(summary.seconds || 0), "summed over quests");
  summed.setAttribute("data-tip", "Each quest's credited play, summed over quests: play that counted for two quests counts twice");
  summed.tabIndex = 0;
  strip.appendChild(summed);
  strip.appendChild(stat("First quest", day(summary.first)));
  strip.appendChild(stat("Last quest", day(summary.last)));
  if (byType.length) strip.appendChild(stat("By type", count(byType.length, "type"), list(byType)));
  if (byDevice.length) strip.appendChild(stat("By device", count(byDevice.length, "device"), list(byDevice)));

  // The breakdown tab.
  function fillBreakdown(id, rows, what) {
    var body = document.getElementById(id);
    rows.forEach(function (r) {
      var tr = el("tr");
      tr.appendChild(el("td", "", r.name));
      tr.appendChild(el("td", "col-num", r.n.toLocaleString()));
      tr.appendChild(el("td", "col-num", duration(r.sec)));
      body.appendChild(tr);
    });
    if (!rows.length) {
      var tr = el("tr");
      var td = el("td", "empty", "No quests with a " + what);
      td.colSpan = 3;
      tr.appendChild(td);
      body.appendChild(tr);
    }
  }
  fillBreakdown("by-type", byType, "type");
  fillBreakdown("by-device", byDevice, "device");

  // The per-game totals tab, most credited time first (the data's order).
  var gameRows = document.getElementById("game-rows");
  totals.forEach(function (g) {
    var tr = el("tr");
    var art = el("td", "col-art");
    art.appendChild(thumbFor(g));
    tr.appendChild(art);
    var name = el("td", "");
    var title = el("div", "title", g.t || "—");
    if (g.f) title.setAttribute("data-tip", g.f);
    name.appendChild(title);
    name.appendChild(el("div", "sys-inline", [systemName(g.s), day(g.last)].filter(Boolean).join(" · ")));
    tr.appendChild(name);
    var system = el("td", "col-system");
    system.appendChild(systemName(g.s) ? document.createTextNode(systemName(g.s)) : dash());
    tr.appendChild(system);
    tr.appendChild(el("td", "col-num", (g.n || 0).toLocaleString()));
    tr.appendChild(el("td", "col-num", duration(g.sec || 0)));
    tr.appendChild(el("td", "col-date", day(g.last)));
    gameRows.appendChild(tr);
  });
  if (!totals.length) {
    var none = el("tr");
    var cell = el("td", "empty", "No games yet");
    cell.colSpan = 6;
    none.appendChild(cell);
    gameRows.appendChild(none);
  }

  // The feed.
  function questItem(q) {
    var li = el("li", "quest");
    li.appendChild(thumbFor(q));
    var body = el("div", "body");
    var title = el("div", "title", questTitle(q));
    if (q.f) title.setAttribute("data-tip", q.f);
    body.appendChild(title);
    var meta = el("div", "meta");
    meta.appendChild(el("span", "kind", typeName(q.ty)));
    if (systemName(q.s)) meta.appendChild(el("span", "", systemName(q.s)));
    if (deviceName(q.d)) meta.appendChild(el("span", "", deviceName(q.d)));
    var when = el("span", "", num(q.at) ? "Done " + day(q.at) : "Done —");
    if (num(q.at)) {
      when.setAttribute("data-tip", "Done " + moment(q.at) + (num(q.from) ? " · assigned " + moment(q.from) : ""));
      when.tabIndex = 0;
    }
    meta.appendChild(when);
    body.appendChild(meta);
    var target = goal(q.tg);
    if (target) body.appendChild(el("div", "goal", target));
    var credited = (q.cr || []).filter(function (c) { return Array.isArray(c); });
    if (credited.length) {
      var ul = el("ul", "credited");
      ul.setAttribute("aria-label", "Play credited");
      credited.forEach(function (c) {
        var pill = el("li", "cpill", (c[0] || "?") + " ");
        pill.appendChild(el("b", "", duration(c[1])));
        ul.appendChild(pill);
      });
      body.appendChild(ul);
    }
    li.appendChild(body);
    return li;
  }

  var selects = {type: document.getElementById("f-type"), system: document.getElementById("f-system"),
                 device: document.getElementById("f-device")};
  var choices = {
    type: types.map(function (t, i) { return {id: t[0], value: i, name: t[1]}; }),
    system: systems.map(function (s, i) { return {id: s[0], value: i, name: s[1]}; }),
    device: devices.map(function (d, i) { return {id: d[0], value: i, name: d[1]}; })
  };
  var field = {type: "ty", system: "s", device: "d"};
  Object.keys(selects).forEach(function (kind) {
    choices[kind].slice().sort(function (a, b) { return a.name.localeCompare(b.name); }).forEach(function (c) {
      var option = el("option", "", c.name);
      option.value = c.id;
      selects[kind].appendChild(option);
    });
  });

  var feed = document.getElementById("feed");
  var counter = document.getElementById("count");
  var items = quests.map(function (q) { return {quest: q, li: null}; });
  function picked(kind) {
    var id = selects[kind].value;
    var hit = choices[kind].filter(function (c) { return c.id === id; })[0];
    return hit ? hit.value : null;
  }
  function drawFeed() {
    hidePops();
    var wanted = {type: picked("type"), system: picked("system"), device: picked("device")};
    var shown = items.filter(function (item) {
      return Object.keys(wanted).every(function (kind) {
        return wanted[kind] === null || item.quest[field[kind]] === wanted[kind];
      });
    });
    var fragment = document.createDocumentFragment();
    shown.forEach(function (item) {
      if (!item.li) item.li = questItem(item.quest);
      fragment.appendChild(item.li);
    });
    if (!shown.length) fragment.appendChild(el("li", "empty", items.length ? "No quests match the filters" : "No quests yet"));
    feed.textContent = "";
    feed.appendChild(fragment);
    counter.textContent = shown.length.toLocaleString() + " of " + count(items.length, "quest");
  }

  var tabs = Array.prototype.slice.call(document.querySelectorAll("[role=tab]"));
  var view = "feed";
  function showView(name) {
    view = tabs.some(function (t) { return t.getAttribute("data-view") === name; }) ? name : "feed";
    tabs.forEach(function (tab) {
      var on = tab.getAttribute("data-view") === view;
      tab.setAttribute("aria-selected", on ? "true" : "false");
      tab.tabIndex = on ? 0 : -1;
      document.getElementById(tab.getAttribute("aria-controls")).hidden = !on;
    });
    hidePops();
  }

  function writeHash() {
    var out = new URLSearchParams();
    if (view !== "feed") out.set("view", view);
    Object.keys(selects).forEach(function (kind) { if (selects[kind].value) out.set(kind, selects[kind].value); });
    var hash = out.toString();
    try {
      if (hash) history.replaceState(null, "", "#" + hash);
      else history.replaceState(null, "", location.pathname + location.search);
    } catch (e) {
      // Some browsers refuse replaceState on file:// pages; the page still works without the hash.
    }
  }
  function applyHash() {
    var hash = new URLSearchParams(location.hash.slice(1));
    Object.keys(selects).forEach(function (kind) {
      var id = hash.get(kind) || "";
      selects[kind].value = choices[kind].some(function (c) { return c.id === id; }) ? id : "";
    });
    showView(hash.get("view") || "feed");
    drawFeed();
  }

  tabs.forEach(function (tab, i) {
    tab.addEventListener("click", function () { showView(tab.getAttribute("data-view")); writeHash(); });
    tab.addEventListener("keydown", function (event) {
      var step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
      if (!step) return;
      var next = tabs[(i + step + tabs.length) % tabs.length];
      next.focus();
      showView(next.getAttribute("data-view"));
      writeHash();
    });
  });
  Object.keys(selects).forEach(function (kind) {
    selects[kind].addEventListener("change", function () { drawFeed(); writeHash(); });
  });
  document.getElementById("clear").addEventListener("click", function () {
    Object.keys(selects).forEach(function (kind) { selects[kind].value = ""; });
    drawFeed();
    writeHash();
  });
  window.addEventListener("hashchange", applyHash);
  window.addEventListener("scroll", hidePops, {passive: true});
  applyHash();
})();
