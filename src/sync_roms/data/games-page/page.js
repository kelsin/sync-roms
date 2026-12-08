(function () {
  "use strict";
  var data = JSON.parse(document.getElementById("page-data").textContent);
  var sprites = data.sprites || {};
  var systems = data.systems || [];
  var tagDefs = data.tags || [];
  var collections = data.collections || [];
  var genres = data.genres || [];
  var flags = data.flags || {};
  var collectionsPage = typeof data.collections_page === "string" ? data.collections_page : "../";
  var ROW = 69, BUFFER = 20, COLUMNS = 7;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function plain(text) {
    return String(text).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }
  function has(list, value) { return (list || []).indexOf(value) !== -1; }
  function dash() { return el("span", "dash", "—"); }

  var languages = [];
  (data.games || []).forEach(function (g) {
    (g.l || []).forEach(function (code) { if (languages.indexOf(code) === -1) languages.push(code); });
  });
  languages.sort();
  var games = (data.games || []).map(function (g, i) {
    return {game: g, index: i, key: plain(g.t), year: parseInt(g.y, 10) || 0, tr: null};
  });

  // Each filter box's options: {id (in the hash), value (what a game holds), name, label}.
  var options = {
    system: systems.map(function (s, i) { return {id: s[0], value: i, name: s[1], label: s[1]}; }),
    tags: tagDefs.map(function (t, i) { return {id: t[0], value: i, name: t[1], label: t[2] + " " + t[1]}; }),
    coll: collections.map(function (c, i) { return {id: c[0], value: i, name: c[1], label: c[1]}; }),
    lang: languages.map(function (code, i) {
      return {id: code, value: code, name: code, label: flags[code] ? flags[code] + " " + code : code};
    }),
    genre: genres.map(function (name, i) { return {id: String(i), value: i, name: name, label: name}; })
  };
  var picked = {system: [], tags: [], coll: [], lang: [], genre: []};
  var boxes = {};

  Object.keys(options).forEach(function (kind) {
    var list = document.getElementById("dl-" + kind);
    options[kind].slice().sort(function (a, b) { return a.name.localeCompare(b.name); }).forEach(function (o) {
      var option = el("option");
      option.value = o.label;
      list.appendChild(option);
    });
  });
  Array.prototype.forEach.call(document.querySelectorAll(".box"), function (box) {
    var kind = box.getAttribute("data-kind");
    var input = box.querySelector("input");
    var chips = box.querySelector(".chips");
    function render() {
      chips.textContent = "";
      options[kind].filter(function (o) { return has(picked[kind], o); }).forEach(function (o) {
        var chip = el("button", "chip", o.label + " ×");
        chip.type = "button";
        chip.title = "Remove " + o.name;
        chip.setAttribute("aria-label", "Remove " + o.label);
        chip.addEventListener("click", function () {
          picked[kind] = picked[kind].filter(function (x) { return x !== o; });
          render();
          update();
        });
        chips.appendChild(chip);
      });
    }
    // typing: the text as typed so far, where an exact name is picked only when no other option starts with it
    // (System "PlayStation" while typing "PlayStation 2"); a datalist pick or Enter picks it at once.
    function add(typed, prefix, typing) {
      var text = typed.trim().toLowerCase();
      if (!text) return false;
      var free = options[kind].filter(function (o) { return !has(picked[kind], o); });
      var hits = free.filter(function (o) {
        return o.name.toLowerCase() === text || o.label.toLowerCase() === text;
      });
      if (typing && hits.length === 1 && free.some(function (o) {
        return o !== hits[0] && (o.name.toLowerCase().indexOf(text) === 0 || o.label.toLowerCase().indexOf(text) === 0);
      })) return false;
      if (!hits.length && prefix) {
        hits = free.filter(function (o) { return o.name.toLowerCase().indexOf(text) !== -1; });
        if (hits.length !== 1) hits = [];
      }
      if (hits.length !== 1) return false;
      picked[kind].push(hits[0]);
      input.value = "";
      render();
      update();
      return true;
    }
    input.addEventListener("input", function (event) {
      add(input.value, false, Boolean(event.inputType) && event.inputType !== "insertReplacementText");
    });
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") { event.preventDefault(); add(input.value, true); }
    });
    boxes[kind] = {input: input, render: render};
  });

  var home = document.getElementById("home");
  if (typeof data.collections_page === "string" && !document.getElementById("site-nav")) {
    var collLink = el("a", "", "← Collections");
    collLink.href = data.collections_page;
    home.appendChild(collLink);
  }
  if (typeof data.quests_page === "string" && !document.getElementById("site-nav")) {
    var questsLink = el("a", "", "Quests \u2192");
    questsLink.href = data.quests_page;
    home.appendChild(questsLink);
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

  function gameRow(game) {
    var row = el("tr", "game");
    var artCell = el("td", "col-art");
    var thumb = game.img ? el("span", "thumb") : titleCard(game.t, (systems[game.s] || [])[0]);
    if (game.img) {
      var small = document.createElement("img");
      small.loading = "lazy";
      small.alt = "";
      small.src = game.img.s;
      thumb.appendChild(small);
      thumb.tabIndex = 0;
      thumb.setAttribute("aria-label", "Box art of " + game.t);
      thumb.addEventListener("mouseenter", function () { showArt(thumb, game); });
      thumb.addEventListener("mouseleave", hidePops);
      thumb.addEventListener("focus", function () { showArt(thumb, game); });
      thumb.addEventListener("blur", hidePops);
      thumb.addEventListener("click", function () { showArt(thumb, game); });
    }
    artCell.appendChild(thumb);
    row.appendChild(artCell);

    var system = (systems[game.s] || [])[1] || "—";
    var name = el("td", "");
    var nameBox = el("div", "clip");
    var urls = game.u || [];
    var title = el("div", "title", urls.length ? undefined : game.t);
    if (urls.length) {
      var main = el("a", "rom-link", game.t);
      main.href = urls[0];
      main.rel = "noopener";
      title.appendChild(main);
      urls.slice(1).forEach(function (u, i) {
        title.appendChild(document.createTextNode(" "));
        var more = el("a", "rom-link rom-more", "file " + (i + 2));
        more.href = u;
        more.rel = "noopener";
        title.appendChild(more);
      });
    }
    if (game.f && game.f.length) title.setAttribute("data-tip", game.f.join(" · "));
    if (game.tr) {
      var badge = el("span", "badge", "T-En");
      badge.setAttribute("data-tip", "Fan translation into English");
      title.appendChild(badge);
    }
    nameBox.appendChild(title);
    nameBox.appendChild(el("div", "sys-inline", system + (game.y ? " · " + game.y : "")));
    name.appendChild(nameBox);
    row.appendChild(name);
    row.appendChild(el("td", "col-system", system));
    row.appendChild(el("td", "col-year", game.y || "—"));

    var langCell = el("td", "col-lang");
    (game.l || []).forEach(function (code) {
      var span = el("span", game.lr ? "lang region" : "lang", flags[code] ? flags[code] + " " + code : code);
      if (game.lr) span.setAttribute("data-tip", "From the region in the file name");
      langCell.appendChild(span);
    });
    if (!langCell.childNodes.length) langCell.appendChild(dash());
    row.appendChild(langCell);

    var tagCell = el("td", "col-tags");
    (game.g || []).forEach(function (i) {
      var def = tagDefs[i];
      if (!def) return;
      var span = el("span", "tag", def[2]);
      span.setAttribute("data-tip", def[1]);
      span.setAttribute("aria-label", def[1]);
      span.tabIndex = 0;
      tagCell.appendChild(span);
    });
    if (!tagCell.childNodes.length) tagCell.appendChild(dash());
    row.appendChild(tagCell);

    var collCell = el("td", "col-colls");
    var collBox = el("div", "clip");
    (game.c || []).forEach(function (i) {
      var c = collections[i];
      if (!c) return;
      var pill = el("a", "cpill", c[1]);
      pill.href = collectionsPage + "#c=" + encodeURIComponent(c[0]);
      pill.title = "Open " + c[1] + " on the collections page";
      collBox.appendChild(pill);
    });
    collCell.appendChild(collBox.childNodes.length ? collBox : dash());
    row.appendChild(collCell);
    return row;
  }

  var search = document.getElementById("search");
  var trSelect = document.getElementById("tr");
  var inSelect = document.getElementById("in");
  var y0 = document.getElementById("y0");
  var y1 = document.getElementById("y1");
  var count = document.getElementById("count");
  var tbody = document.getElementById("rows");
  var sortButtons = Array.prototype.slice.call(document.querySelectorAll(".sort"));
  var sortKey = "name", sortDir = 1;
  var ordered = games, matching = games, drawn = null;

  function sortGames() {
    function tie(a, b) { return a.index - b.index; }  // the data's own order: by name
    function systemName(r) { return (systems[r.game.s] || [])[1] || ""; }
    ordered = games.slice().sort(function (a, b) {
      if (sortKey === "year") {  // no known year sorts last in either direction
        var ya = a.game.y || "", yb = b.game.y || "";
        if (!ya !== !yb) return ya ? -1 : 1;
        return ya.localeCompare(yb) * sortDir || tie(a, b);
      }
      var order = sortKey === "system" ? systemName(a).localeCompare(systemName(b)) : 0;
      return (order || tie(a, b)) * sortDir;
    });
    sortButtons.forEach(function (button) {
      var key = button.getAttribute("data-k");
      var on = key === sortKey;
      button.textContent = button.textContent.replace(/ [▲▼]$/, "") + (on ? (sortDir > 0 ? " ▲" : " ▼") : "");
      button.classList.toggle("on", on);
      button.parentNode.setAttribute("aria-sort", on ? (sortDir > 0 ? "ascending" : "descending") : "none");
    });
  }

  function filter() {
    var query = plain(search.value.trim());
    var from = parseInt(y0.value, 10) || 0, to = parseInt(y1.value, 10) || 0;
    var tr = trSelect.value, inColl = inSelect.value;
    var sys = picked.system.map(function (o) { return o.value; });
    var tagsWanted = picked.tags.map(function (o) { return o.value; });
    var colls = picked.coll.map(function (o) { return o.value; });
    var langs = picked.lang.map(function (o) { return o.value; });
    var genreWanted = picked.genre.map(function (o) { return o.value; });
    function any(list, wanted) {
      return !wanted.length || wanted.some(function (w) { return has(list, w); });
    }
    matching = ordered.filter(function (r) {
      var g = r.game;
      if (query && r.key.indexOf(query) === -1) return false;
      if (sys.length && !has(sys, g.s)) return false;
      if (!tagsWanted.every(function (t) { return has(g.g, t); })) return false;
      if (!any(g.c, colls) || !any(g.l, langs)) return false;
      if (genreWanted.length && !has(genreWanted, g.n)) return false;
      if (tr === "only" && !g.tr) return false;
      if (tr === "no" && g.tr) return false;
      if (inColl === "in" && !(g.c || []).length) return false;
      if (inColl === "out" && (g.c || []).length) return false;
      if ((from || to) && !r.year) return false;
      if (from && r.year < from) return false;
      if (to && r.year > to) return false;
      return true;
    });
    count.textContent = matching.length.toLocaleString() + " of " + games.length.toLocaleString() + " games";
  }

  function spacer(height) {
    var row = el("tr", "spacer");
    var cell = el("td");
    cell.colSpan = COLUMNS;
    cell.style.height = height + "px";
    row.appendChild(cell);
    return row;
  }

  // Draws only the matching rows near the screen, between two spacer rows that stand in for the rest.
  function draw(force) {
    if (!matching.length) {
      if (drawn === "none" && !force) return;
      drawn = "none";
      hidePops();
      tbody.textContent = "";
      var none = el("tr", "nomatch");
      var cell = el("td", "", "No games match the filters");
      cell.colSpan = COLUMNS;
      none.appendChild(cell);
      tbody.appendChild(none);
      return;
    }
    var top = tbody.getBoundingClientRect().top;
    var first = Math.floor(-top / ROW), last = Math.ceil((window.innerHeight - top) / ROW);
    var start = Math.max(0, Math.min(first, matching.length) - BUFFER);
    var end = Math.min(matching.length, Math.max(last, 0) + BUFFER);
    if (!force && drawn && drawn[0] === start && drawn[1] === end) return;
    drawn = [start, end];
    hidePops();
    var fragment = document.createDocumentFragment();
    fragment.appendChild(spacer(start * ROW));
    for (var i = start; i < end; i++) {
      var r = matching[i];
      if (!r.tr) r.tr = gameRow(r.game);
      r.tr.classList.toggle("alt", i % 2 === 1);
      fragment.appendChild(r.tr);
    }
    fragment.appendChild(spacer((matching.length - end) * ROW));
    tbody.textContent = "";
    tbody.appendChild(fragment);
  }

  var frame = 0;
  function schedule() {
    if (frame) return;
    frame = window.requestAnimationFrame(function () {
      frame = 0;
      draw(false);
    });
  }

  function hashParams() {
    var out = new URLSearchParams();
    var query = search.value.trim();
    if (query) out.set("q", query);
    [["system", "system"], ["tags", "tags"], ["coll", "coll"], ["lang", "lang"], ["genre", "genre"]].forEach(function (p) {
      if (picked[p[0]].length) out.set(p[1], picked[p[0]].map(function (o) { return o.id; }).join(","));
    });
    if (trSelect.value) out.set("tr", trSelect.value);
    if (inSelect.value) out.set("in", inSelect.value);
    if (y0.value) out.set("y0", y0.value);
    if (y1.value) out.set("y1", y1.value);
    if (sortKey !== "name" || sortDir !== 1) out.set("sort", (sortDir < 0 ? "-" : "") + sortKey);
    return out;
  }
  function writeHash() {
    var hash = hashParams().toString();
    try {
      if (hash) history.replaceState(null, "", "#" + hash);
      else history.replaceState(null, "", location.pathname + location.search);
    } catch (e) {
      // Some browsers refuse replaceState on file:// pages; the page still works without the hash.
    }
  }

  function update() {
    filter();
    draw(true);
    writeHash();
  }

  function selectValue(select, value) {
    var known = Array.prototype.some.call(select.options, function (o) { return o.value === value; });
    select.value = known ? value : "";
  }
  function year(value) { return /^\d{1,4}$/.test(value || "") ? value : ""; }
  function applyHash() {
    var hash = new URLSearchParams(location.hash.slice(1));
    search.value = hash.get("q") || "";
    Object.keys(picked).forEach(function (kind) {
      var ids = (hash.get(kind) || "").split(",");
      picked[kind] = options[kind].filter(function (o) { return ids.indexOf(o.id) !== -1; });
      boxes[kind].input.value = "";
      boxes[kind].render();
    });
    selectValue(trSelect, hash.get("tr") || "");
    selectValue(inSelect, hash.get("in") || "");
    y0.value = year(hash.get("y0"));
    y1.value = year(hash.get("y1"));
    var sort = hash.get("sort") || "";
    var key = sort.replace(/^-/, "");
    sortKey = ["name", "system", "year"].indexOf(key) !== -1 ? key : "name";
    sortDir = sortKey === key && sort.charAt(0) === "-" ? -1 : 1;
    sortGames();
    update();
  }

  sortButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      var key = button.getAttribute("data-k");
      if (sortKey === key) sortDir = -sortDir;
      else { sortKey = key; sortDir = 1; }
      sortGames();
      update();
    });
  });
  [search, y0, y1].forEach(function (input) { input.addEventListener("input", update); });
  [trSelect, inSelect].forEach(function (select) { select.addEventListener("change", update); });
  document.getElementById("clear").addEventListener("click", function () {
    search.value = "";
    y0.value = "";
    y1.value = "";
    trSelect.value = "";
    inSelect.value = "";
    Object.keys(picked).forEach(function (kind) {
      picked[kind] = [];
      boxes[kind].input.value = "";
      boxes[kind].render();
    });
    update();
  });
  window.addEventListener("hashchange", applyHash);
  window.addEventListener("scroll", schedule, {passive: true});
  window.addEventListener("resize", schedule);
  applyHash();
})();
