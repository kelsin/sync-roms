(function () {
  "use strict";
  var data = JSON.parse(document.getElementById("page-data").textContent);
  var sprites = data.sprites || {};
  var tagDefs = data.tags || {};
  var systems = data.systems || {};
  var list = data.collections || [];
  var hasPaths = list.some(function (c) { return (c.games || []).some(function (g) { return (g.paths || []).length && !(g.urls || []).length; }); });
  var hasArt = list.some(function (c) { return (c.games || []).some(function (g) { return g.img; }); });
  var pressed = new Set();
  var cards = [];
  var current = null;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function plural(n, word) { return n + " " + word + (n === 1 ? "" : "s"); }
  function byName(a, b) { return a.name.localeCompare(b.name); }
  function formatSize(n) {
    var units = ["B", "KB", "MB", "GB", "TB"], i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return (i === 0 ? String(n) : n.toFixed(n < 10 ? 2 : n < 100 ? 1 : 0)) + " " + units[i];
  }
  function sizeTotal(game) { return game.size ? game.size.rom + game.size.art : -1; }

  var pop = el("div", "size-pop");
  pop.hidden = true;
  document.body.appendChild(pop);
  function showPop(target, size) {
    pop.textContent = "";
    [["ROM", size.rom], ["Art data", size.art], ["Total", size.rom + size.art]].forEach(function (r) {
      var cls = r[0] === "Total" ? "sum" : "";
      pop.appendChild(el("span", cls, r[0]));
      pop.appendChild(el("span", cls, formatSize(r[1])));
    });
    pop.hidden = false;
    var box = target.getBoundingClientRect(), width = pop.offsetWidth, height = pop.offsetHeight;
    var left = Math.max(8, Math.min(box.right - width, window.innerWidth - width - 8));
    var top = box.bottom + 6 + height > window.innerHeight ? box.top - height - 6 : box.bottom + 6;
    pop.style.left = left + "px";
    pop.style.top = Math.max(8, top) + "px";
  }
  function hidePop() { pop.hidden = true; tip.hidden = true; artPop.hidden = true; artFor = null; }
  // The box art picture lives on the body too, so no row can clip it.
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
    artCap.textContent = game.title;
    artPop.hidden = false;
    placeArt();
  }
  // The tag tooltip lives on the body, so no row or header border can clip it.
  var tip = el("div", "tip");
  tip.hidden = true;
  document.body.appendChild(tip);
  function tagOf(event) { return event.target.closest ? event.target.closest(".tag[data-tip]") : null; }
  function showTip(event) {
    var tag = tagOf(event);
    if (!tag) return;
    tip.textContent = tag.getAttribute("data-tip");
    tip.hidden = false;
    var box = tag.getBoundingClientRect(), width = tip.offsetWidth, height = tip.offsetHeight;
    var left = Math.max(8, Math.min(box.left + box.width / 2 - width / 2, window.innerWidth - width - 8));
    var top = box.top - height - 6 < 8 ? box.bottom + 6 : box.top - height - 6;
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }
  function hideTip(event) { if (tagOf(event)) tip.hidden = true; }
  document.addEventListener("mouseover", showTip);
  document.addEventListener("mouseout", hideTip);
  document.addEventListener("focusin", showTip);
  document.addEventListener("focusout", hideTip);
  document.addEventListener("scroll", hidePop, {capture: true, passive: true});
  document.addEventListener("click", function (event) {
    if (!event.target.classList || !event.target.classList.contains("size-val")) hidePop();
  });

  var select = document.getElementById("system");
  var all = el("option", "", "All systems");
  all.value = "";
  select.appendChild(all);
  Object.keys(systems).map(function (id) { return {id: id, name: systems[id]}; }).sort(byName)
    .forEach(function (s) {
      var option = el("option", "", s.name);
      option.value = s.id;
      select.appendChild(option);
    });

  var chips = document.getElementById("chips");
  var tagInput = document.getElementById("tag-input");
  var tagList = Object.keys(tagDefs).map(function (id) {
    return {id: id, name: tagDefs[id].name, emoji: tagDefs[id].emoji};
  }).sort(byName);
  var options = document.getElementById("tag-options");
  tagList.forEach(function (t) {
    var option = el("option");
    option.value = t.emoji + " " + t.name;
    options.appendChild(option);
  });
  function renderChips() {
    chips.textContent = "";
    tagList.filter(function (t) { return pressed.has(t.id); }).forEach(function (t) {
      var chip = el("button", "chip", t.emoji + " " + t.name + " \u00d7");
      chip.type = "button";
      chip.title = "Remove " + t.name;
      chip.setAttribute("aria-label", "Remove tag " + t.name);
      chip.addEventListener("click", function () {
        pressed.delete(t.id);
        renderChips();
        update();
      });
      chips.appendChild(chip);
    });
  }
  function addTag(typed, prefix) {
    var text = typed.trim().toLowerCase();
    if (!text) return false;
    var free = tagList.filter(function (t) { return !pressed.has(t.id); });
    var hits = free.filter(function (t) {
      return t.name.toLowerCase() === text || (t.emoji + " " + t.name).toLowerCase() === text;
    });
    if (!hits.length && prefix) {
      hits = free.filter(function (t) { return t.name.toLowerCase().indexOf(text) !== -1; });
      if (hits.length !== 1) hits = [];
    }
    if (hits.length !== 1) return false;
    pressed.add(hits[0].id);
    tagInput.value = "";
    renderChips();
    update();
    return true;
  }
  tagInput.addEventListener("input", function () { addTag(tagInput.value, false); });
  tagInput.addEventListener("keydown", function (event) {
    if (event.key === "Enter") { event.preventDefault(); addTag(tagInput.value, true); }
  });

  function fallbackCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try {
      return document.execCommand("copy") === true;
    } catch (e) {
      return false;
    } finally {
      document.body.removeChild(area);
    }
  }
  function copy(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () { return true; },
        function () { return fallbackCopy(text); });
    }
    return Promise.resolve(fallbackCopy(text));
  }
  function copyButton(button, text, label) {
    var timer;
    button.addEventListener("click", function () {
      copy(text()).then(function (ok) {
        button.textContent = ok ? "Copied" : "Copy failed";
        button.classList.toggle("done", ok);
        clearTimeout(timer);
        timer = setTimeout(function () {
          button.textContent = label;
          button.classList.remove("done");
        }, 1500);
      });
    });
  }

  function exportButton(c) {
    var button = el("button", "copy export", "Export");
    button.type = "button";
    button.title = "Download this collection for sync-roms collections import";
    button.addEventListener("click", function (event) {
      event.stopPropagation();
      var blob = new Blob([JSON.stringify(c.export, null, 2) + "\n"], {type: "application/json"});
      var url = URL.createObjectURL(blob);
      var link = document.createElement("a");
      link.href = url;
      link.download = c.id + ".json";
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(function () { URL.revokeObjectURL(url); }, 0);
    });
    button.addEventListener("keydown", function (event) { event.stopPropagation(); });
    return button;
  }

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

  var sortKey = "year", sortDir = 1;
  var bar = document.querySelector(".bar");

  function gameRow(game) {
    var row = el("tr", "game");
    if (hasArt) {
      var artCell = el("td", "col-art");
      var thumb = game.img ? el("span", "thumb") : titleCard(game.title, game.system);
      if (game.img) {
        var small = document.createElement("img");
        small.loading = "lazy";
        small.alt = "";
        small.src = game.img.s;
        thumb.appendChild(small);
        thumb.tabIndex = 0;
        thumb.setAttribute("aria-label", "Box art of " + game.title);
        thumb.addEventListener("mouseenter", function () { showArt(thumb, game); });
        thumb.addEventListener("mouseleave", hidePop);
        thumb.addEventListener("focus", function () { showArt(thumb, game); });
        thumb.addEventListener("blur", hidePop);
        thumb.addEventListener("click", function (event) {
          event.stopPropagation();
          hidePop();
          showArt(thumb, game);
        });
      }
      artCell.appendChild(thumb);
      row.appendChild(artCell);
    }
    var name = el("td", "");
    var titleText = game.flag ? game.title + " " + game.flag : game.title;
    var urls = (game.urls || []).filter(function (u) { return /^https?:\/\//i.test(u); });
    var titleDiv = el("div", "title", urls.length ? undefined : titleText);
    if (urls.length) {
      var main = el("a", "rom-link", titleText);
      main.href = urls[0];
      main.rel = "noopener";
      titleDiv.appendChild(main);
      urls.slice(1).forEach(function (u, i) {
        titleDiv.appendChild(document.createTextNode(" "));
        var more = el("a", "rom-link rom-more", "file " + (i + 2));
        more.href = u;
        more.rel = "noopener";
        titleDiv.appendChild(more);
      });
    }
    name.appendChild(titleDiv);
    name.appendChild(el("div", "sys-inline", systems[game.system] || game.system));
    row.appendChild(name);
    row.appendChild(el("td", "col-system", systems[game.system] || game.system));
    row.appendChild(el("td", "col-year", game.year || "\u2014"));
    var sizeCell = el("td", "col-size");
    if (game.size) {
      var val = el("span", "size-val", formatSize(sizeTotal(game)));
      val.tabIndex = 0;
      val.setAttribute("aria-label", "Size " + formatSize(sizeTotal(game)) + ": ROM " + formatSize(game.size.rom) +
        ", art data " + formatSize(game.size.art));
      val.addEventListener("mouseenter", function () { showPop(val, game.size); });
      val.addEventListener("mouseleave", hidePop);
      val.addEventListener("focus", function () { showPop(val, game.size); });
      val.addEventListener("blur", hidePop);
      val.addEventListener("click", function () { showPop(val, game.size); });
      sizeCell.appendChild(val);
    } else {
      sizeCell.appendChild(el("span", "size-none", "\u2014"));
    }
    row.appendChild(sizeCell);
    var tagCell = el("td", "col-tags cell-tags");
    (game.tags || []).filter(function (id) { return tagDefs[id]; }).sort(function (a, b) {
      return tagDefs[a].name.localeCompare(tagDefs[b].name);
    }).forEach(function (id) {
      var def = tagDefs[id];
      var span = el("span", "", def.emoji);
      span.className = "tag";
      span.setAttribute("data-tip", def.name);
      span.setAttribute("aria-label", def.name);
      span.tabIndex = 0;
      tagCell.appendChild(span);
    });
    row.appendChild(tagCell);
    if (hasPaths) {
      var paths = (game.paths || []).join("\n");
      var button = el("button", "copy", "Copy");
      button.type = "button";
      button.title = paths;
      copyButton(button, function () { return paths; }, "Copy");
      var last = el("td", "col-copy");
      last.appendChild(button);
      row.appendChild(last);
    }
    return row;
  }

  function tagsOf(c) {
    var seen = {};
    (c.games || []).forEach(function (g) {
      (g.tags || []).forEach(function (id) { if (tagDefs[id]) seen[id] = true; });
    });
    return Object.keys(seen).map(function (id) { return {id: id, name: tagDefs[id].name, emoji: tagDefs[id].emoji}; })
      .sort(byName);
  }

  if (typeof data.games === "string") {
    var games = el("a", "games-link", "All games \u2192");
    games.href = data.games;
    var h = document.querySelector("header");
    h.insertBefore(games, h.querySelector("h1"));
  }
  if (typeof data.quests === "string") {
    var quests = el("a", "games-link", "Quests \u2192");
    quests.href = data.quests;
    var hq = document.querySelector("header");
    hq.insertBefore(quests, hq.querySelector("h1"));
  }

  var grid = document.getElementById("grid");
  list.forEach(function (c) {
    var row = el("article", "row");
    var art = c.art || {};
    var head = el("div", "rhead");
    var text = el("div", "rtext");
    var title = el("div", "rtitle");
    title.appendChild(el("h2", "name", c.name));
    if (c.export) title.appendChild(exportButton(c));
    text.appendChild(title);
    if (c.description) text.appendChild(el("p", "desc", c.description));
    var pills = el("div", "pills");
    var meta = el("span", "pill meta");
    pills.appendChild(meta);
    function stat(value, label) {
      var pill = el("span", "pill");
      pill.appendChild(el("b", "", value));
      pill.appendChild(document.createTextNode(label));
      return pill;
    }
    if (c.size && (c.games || []).some(function (g) { return g.size; })) {
      [["Total", c.size.rom + c.size.art], ["ROMs", c.size.rom], ["Scraped Data", c.size.art]].forEach(function (p) {
        pills.appendChild(stat(formatSize(p[1]), p[0]));
      });
    }
    text.appendChild(pills);
    var tagLine = el("div", "pills tags");
    tagsOf(c).forEach(function (t) {
      var span = el("span", "tag", t.emoji);
      span.setAttribute("data-tip", t.name);
      span.setAttribute("aria-label", t.name);
      span.tabIndex = 0;
      tagLine.appendChild(span);
    });
    if (tagLine.childNodes.length) text.appendChild(tagLine);
    head.appendChild(text);
    var pics = el("div", "pics");
    [["box", "box"], ["band", "band"], ["zelda", "Zelda"]].forEach(function (kind) {
      if (!art[kind[0]]) return;
      var img = document.createElement("img");
      img.loading = "lazy";
      img.src = art[kind[0]];
      img.alt = c.name + " " + kind[1];
      pics.appendChild(img);
    });
    if (pics.childNodes.length) head.appendChild(pics);
    row.appendChild(head);
    var games = (c.games || []).map(function (g, i) { return {game: g, index: i, tr: null}; });
    var entry = {collection: c, row: row, head: head, meta: meta, body: null, games: games, matching: games,
                 filtering: false, ths: null, tbody: null};
    if (games.length) {
      head.setAttribute("role", "button");
      head.tabIndex = 0;
      head.setAttribute("aria-expanded", "false");
      head.addEventListener("click", function () { toggle(entry); });
      head.addEventListener("keydown", function (event) {
        if (event.target === head && (event.key === "Enter" || event.key === " ")) {
          event.preventDefault();
          toggle(entry);
        }
      });
    }
    grid.appendChild(row);
    cards.push(entry);
  });

  function buildBody(entry) {
    var wrap = el("div", "tablewrap");
    var table = el("table", "games");
    var tr = el("tr");
    entry.ths = {};
    (hasArt ? [[null, "", "col-art"]] : []).concat([["name", "Name", ""], ["system", "System", "col-system"], ["year", "Year", "col-year"], ["size", "Size", "col-size"], [null, "Tags", "col-tags"]])
      .concat(hasPaths ? [[null, "", "col-copy"]] : [])
      .forEach(function (col) {
        var th = el("th", col[2]);
        th.scope = "col";
        if (col[0]) {
          var button = el("button", "sort");
          button.type = "button";
          button.addEventListener("click", function () {
            if (sortKey === col[0]) sortDir = -sortDir;
            else { sortKey = col[0]; sortDir = col[0] === "size" ? -1 : 1; }
            cards.forEach(function (other) { if (other.body) renderTable(other); });
          });
          th.appendChild(button);
          entry.ths[col[0]] = {th: th, button: button, label: col[1]};
        } else {
          th.textContent = col[1];
        }
        tr.appendChild(th);
      });
    var thead = el("thead");
    thead.appendChild(tr);
    table.appendChild(thead);
    entry.tbody = el("tbody");
    table.appendChild(entry.tbody);
    wrap.appendChild(table);
    entry.body = wrap;
    entry.row.appendChild(wrap);
  }

  function renderTable(entry) {
    if (!entry.body) buildBody(entry);
    Object.keys(entry.ths).forEach(function (key) {
      var h = entry.ths[key];
      var on = key === sortKey;
      h.button.textContent = h.label + (on ? (sortDir > 0 ? " ▲" : " ▼") : "");
      h.button.classList.toggle("on", on);
      h.th.setAttribute("aria-sort", on ? (sortDir > 0 ? "ascending" : "descending") : "none");
    });
    var rows = entry.matching.slice();
    function tie(a, b) {  // name (the page's title order), then system
      if (a.game.title === b.game.title) {
        return (systems[a.game.system] || a.game.system).localeCompare(systems[b.game.system] || b.game.system) || a.index - b.index;
      }
      return a.index - b.index;
    }
    rows.sort(function (a, b) {
      var order = 0;
      if (sortKey === "size") {  // no known size sorts last in either direction
        var sa = sizeTotal(a.game), sb = sizeTotal(b.game);
        if ((sa < 0) !== (sb < 0)) return sa < 0 ? 1 : -1;
        return (sa - sb) * sortDir || tie(a, b);
      }
      if (sortKey === "year") {  // no known year sorts last in either direction
        var ya = a.game.year || "", yb = b.game.year || "";
        if (!ya !== !yb) return ya ? -1 : 1;
        return ya.localeCompare(yb) * sortDir || tie(a, b);
      }
      if (sortKey === "system") {
        order = (systems[a.game.system] || a.game.system).localeCompare(systems[b.game.system] || b.game.system);
      }
      return (order || tie(a, b)) * sortDir;
    });
    entry.tbody.textContent = "";
    rows.forEach(function (r) {
      if (!r.tr) r.tr = gameRow(r.game);
      entry.tbody.appendChild(r.tr);
    });
    if (!rows.length) {
      var none = el("tr", "nomatch");
      var cell = el("td", "", "No games match the filters");
      cell.colSpan = 5 + (hasPaths ? 1 : 0) + (hasArt ? 1 : 0);
      none.appendChild(cell);
      entry.tbody.appendChild(none);
    }
  }

  var credit = document.getElementById("credit");
  if (data.credit && data.credit.text && data.credit.url) {
    var link = el("a", "", data.credit.text);
    link.href = data.credit.url;
    link.rel = "noopener";
    credit.appendChild(link);
    credit.hidden = false;
  }

  var search = document.getElementById("search");
  var count = document.getElementById("count");
  var empty = document.getElementById("empty");

  function params(collection) {
    var out = new URLSearchParams();
    var query = search.value.trim();
    if (query) out.set("q", query);
    if (select.value) out.set("system", select.value);
    if (pressed.size) out.set("tags", Array.from(pressed).sort().join(","));
    if (collection) out.set("c", collection);
    return out;
  }
  function pageUrl() {
    if (location.origin === "null") return location.href.split("#")[0];
    return location.origin + location.pathname;
  }
  function writeHash() {
    var hash = params(current).toString();
    try {
      if (hash) history.replaceState(null, "", "#" + hash);
      else history.replaceState(null, "", location.pathname + location.search);
    } catch (e) {
      // Some browsers refuse replaceState on file:// pages; the page still works without the hash.
    }
  }
  function barHeight() { return Math.round(bar.getBoundingClientRect().height); }
  function measureBar() {
    document.documentElement.style.setProperty("--bar-h", barHeight() + "px");
  }
  function scrollToRow(entry) {
    var top = entry.row.getBoundingClientRect().top + window.scrollY;
    window.scrollTo(0, top - barHeight() - 12);
  }
  function openEntry() {
    return cards.filter(function (entry) { return entry.collection.id === current; })[0];
  }
  var toast = el("div", "toast");
  toast.hidden = true;
  document.body.appendChild(toast);
  var toastTimer;
  function copyLink(entry) {
    copy(pageUrl() + "#" + params(entry.collection.id).toString()).then(function (ok) {
      toast.textContent = ok ? "Link copied" : "Couldn't copy the link";
      toast.hidden = false;
      clearTimeout(toastTimer);
      toastTimer = setTimeout(function () { toast.hidden = true; }, 1500);
    });
  }
  function toggle(entry) {
    var before = entry.row.getBoundingClientRect().top;
    var closing = current === entry.collection.id;
    current = closing ? null : entry.collection.id;
    update();
    var after = entry.row.getBoundingClientRect().top;
    if (!closing && after !== before) window.scrollBy(0, after - before); // keep the row where it was
    if (entry.row.getBoundingClientRect().top < barHeight()) scrollToRow(entry);
    if (!closing) copyLink(entry);
  }
  function applyHash() {
    var hash = new URLSearchParams(location.hash.slice(1));
    search.value = hash.get("q") || "";
    var system = hash.get("system") || "";
    select.value = Object.prototype.hasOwnProperty.call(systems, system) ? system : "";
    pressed.clear();
    (hash.get("tags") || "").split(",").forEach(function (id) {
      if (id && Object.prototype.hasOwnProperty.call(tagDefs, id)) pressed.add(id);
    });
    renderChips();
    var wanted = hash.get("c");
    var target = cards.filter(function (entry) { return entry.collection.id === wanted && entry.games.length; })[0];
    current = target ? wanted : null;
    update();
    if (target) scrollToRow(target);
  }

  function update() {
    var query = search.value.trim().toLowerCase();
    var system = select.value;
    var filtering = Boolean(query || system || pressed.size);
    var shownCollections = 0, shownGames = 0;
    cards.forEach(function (entry) {
      var nameHit = query && entry.collection.name.toLowerCase().indexOf(query) !== -1;
      entry.matching = entry.games.filter(function (r) {
        var g = r.game;
        return (!query || nameHit || String(g.title).toLowerCase().indexOf(query) !== -1) &&
          (!system || g.system === system) &&
          Array.from(pressed).every(function (t) { return (g.tags || []).indexOf(t) !== -1; });
      });
      var passing = entry.matching.length;
      var picked = entry.collection.id === current;
      var visible = picked || !filtering || passing > 0;
      entry.row.hidden = !visible;
      entry.row.classList.toggle("open", picked);
      entry.head.setAttribute("aria-expanded", picked ? "true" : "false");
      if (picked) renderTable(entry);
      if (entry.body) entry.body.hidden = !picked;
      var total = entry.games.length;
      entry.meta.textContent = "";
      entry.meta.appendChild(el("b", "", String(passing)));
      entry.meta.appendChild(document.createTextNode(
        (filtering && passing !== total ? "of " + total + " " : "") + (total === 1 ? "game" : "games")));
      if (visible) { shownCollections++; shownGames += passing; }
    });
    count.textContent = plural(shownCollections, "collection") + " · " + plural(shownGames, "game");
    if (!list.length) {
      empty.textContent = "No collections yet.";
      empty.hidden = false;
    } else if (!shownCollections) {
      empty.textContent = "No games match.";
      empty.hidden = false;
    } else {
      empty.hidden = true;
    }
    writeHash();
  }

  search.addEventListener("input", update);
  select.addEventListener("change", update);
  document.getElementById("clear").addEventListener("click", function () {
    search.value = "";
    select.value = "";
    pressed.clear();
    tagInput.value = "";
    renderChips();
    update();
  });
  window.addEventListener("hashchange", applyHash);
  window.addEventListener("resize", function () { measureBar(); });
  if (window.ResizeObserver) new ResizeObserver(measureBar).observe(bar);
  // The bar covers the open row's top border while its header is stuck, so the stuck header draws its own.
  function markStuck() {
    var open = openEntry();
    cards.forEach(function (entry) {
      var stuck = entry === open && entry.row.getBoundingClientRect().top < barHeight() - 1;
      entry.row.classList.toggle("stuck", stuck);
    });
  }
  window.addEventListener("scroll", markStuck, { passive: true });
  window.addEventListener("resize", markStuck);
  measureBar();
  applyHash();
})();
