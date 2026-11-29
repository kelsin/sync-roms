"use strict";
(function () {
  const data = JSON.parse(document.getElementById("page-data").textContent || "{}");
  const sections = data.sections || [];
  const STATUS = { added: "Added", replaces: "Replaces", either: "Adds or replaces" };

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function dims(size) { return size[0] + "×" + size[1]; }
  function badge(status) { return STATUS[status] ? el("span", "badge " + status, STATUS[status]) : null; }
  // The anchor: the section and the picture's file stem (the full-size picture's, without "-full", when there is one).
  function stemOf(item) {
    return (item.full || item.img).split("/").pop().replace(/\.png$/, "").replace(/-full$/, "");
  }

  if (data.home) {
    const home = document.getElementById("home");
    home.href = data.home;
    home.hidden = false;
  }
  if ((data.variants || []).length) {
    document.getElementById("variants").textContent =
      "Variants of the theme: " + data.variants.map((v) => v.name).join(", ") + ".";
  }
  if (data.base) {
    const credit = document.getElementById("credit");
    const link = el("a", "", data.base.name);
    link.href = data.base.url;
    link.rel = "noopener";
    credit.append("Built on the ", link, " theme. ", data.base.credit || "");
  }

  const jump = document.getElementById("jump");
  const main = document.getElementById("sections");
  const byId = new Map();
  let selected = null;
  for (const section of sections) {
    const link = el("a");
    link.href = "#" + section.id;
    link.append(el("span", "", section.title), el("span", "count", String(section.items.length)));
    jump.append(link);

    const box = el("section");
    box.id = section.id;
    const h2 = el("h2", "", section.title);
    h2.append(el("span", "count", section.items.length + (section.items.length === 1 ? " picture" : " pictures")));
    const grid = el("div", "grid " + section.id);
    for (const item of section.items) {
      const tile = el("a", "tile");
      tile.id = section.id + "-" + stemOf(item);
      tile.href = "#" + tile.id;
      const art = el("div", "art");
      const img = el("img");
      img.src = item.img;
      img.alt = item.label;
      img.width = item.w;
      img.height = item.h;
      img.decoding = "async";
      img.loading = "lazy";
      art.append(img);
      tile.append(art, el("div", "label", item.label));
      const first = item.files && item.files[0] && item.files[0].size;
      tile.append(el("div", "size", first ? dims(first) : item.w + "×" + item.h));
      const b = badge(item.status);
      if (b) tile.append(b);
      if (item.note) tile.append(el("div", "note", item.note));
      tile.addEventListener("click", (e) => {
        if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        if (selected && selected.tile === tile) { history.pushState(null, "", location.pathname + location.search); select(null); }
        else { history.pushState(null, "", tile.href); select(byId.get(tile.id), "nearest"); }
      });
      grid.append(tile);
      byId.set(tile.id, { item, tile, grid });
    }
    box.append(h2, grid);
    main.append(box);
  }

  const detail = el("div", "detail");
  detail.hidden = true;
  detail.setAttribute("role", "region");
  detail.setAttribute("aria-label", "Selected picture");
  const closeButton = el("button", "detail-close", "×");
  closeButton.type = "button";
  closeButton.setAttribute("aria-label", "Close");
  closeButton.addEventListener("click", () => {
    const tile = selected && selected.tile;
    history.pushState(null, "", location.pathname + location.search);
    select(null);
    if (tile) tile.focus({ preventScroll: true });
  });
  const detailArt = el("div", "detail-art");
  const detailInfo = el("div", "detail-info");
  detail.append(closeButton, detailArt, detailInfo);
  let generation = 0;

  // File rows: paths under options/variants/<id>/ that differ only by id are one line naming their variants.
  function fileRows(files) {
    const rows = [], groups = new Map();
    for (const f of files) {
      const m = /^options\/variants\/([^/*]+)\/(.+)$/.exec(f.path);
      if (!m) { rows.push({ path: f.path, size: f.size, ids: [] }); continue; }
      const key = m[2] + "|" + (f.size || []).join("x");
      let g = groups.get(key);
      if (!g) { g = { path: "options/variants/<variant>/" + m[2], size: f.size, ids: [] }; groups.set(key, g); rows.push(g); }
      if (!g.ids.includes(m[1])) g.ids.push(m[1]);
    }
    return rows;
  }

  function info(entry) {
    const { item, tile } = entry;
    const title = el("div", "title");
    const link = el("a", "", item.label);
    link.href = "#" + tile.id;
    title.append(link);
    const b = badge(item.status);
    if (b) title.append(b);
    detailInfo.replaceChildren(title);
    const shown = item.full ? "shown at a third of its size in the grid" : "";
    if (shown) detailInfo.append(el("div", "meta", shown));
    if (item.note) detailInfo.append(el("div", "meta", item.note));
    if (item.files && item.files.length) {
      const list = el("ul");
      for (const row of fileRows(item.files)) {
        const li = el("li", "", row.path);
        const extra = (row.size ? dims(row.size) : "size unknown") +
          (row.ids.length ? " · in " + row.ids.length + (row.ids.length === 1 ? " variant: " : " variants: ") + row.ids.join(", ") : "");
        li.append(el("span", "dim", extra));
        list.append(li);
      }
      detailInfo.append(list);
    }
  }

  function place(entry) {
    const { tile, grid } = entry;
    detail.remove();
    let last = tile;
    for (let next = tile.nextElementSibling; next && next.offsetTop === tile.offsetTop; next = next.nextElementSibling) last = next;
    last.after(detail);
    const g = grid.getBoundingClientRect(), r = tile.getBoundingClientRect();
    detail.style.setProperty("--caret", Math.round(r.left + r.width / 2 - g.left) + "px");
  }

  function show(entry) {
    const gen = ++generation;
    const { item } = entry;
    place(entry);
    info(entry);
    detailArt.replaceChildren();
    const pics = [[item.full || item.img, item.sel ? "unselected" : ""]];
    if (item.sel) pics.push([item.sel, "selected"]);
    for (const [src, caption] of pics) {
      const fig = el("figure");
      const img = el("img");
      img.src = src;
      img.alt = item.label + (caption ? " (" + caption + ")" : "");
      img.decoding = "async";
      fig.append(img);
      if (caption) fig.append(el("figcaption", "", caption));
      detailArt.append(fig);
    }
    detail.hidden = false;
    return Promise.all([...detailArt.querySelectorAll("img")].map((i) => i.decode().catch(() => {}))).then(() => {
      if (gen === generation) place(entry);
    });
  }

  const root = document.documentElement;
  const firstH2 = main.querySelector("h2");
  function measure() {
    root.style.setProperty("--nav-h", jump.offsetHeight + "px");
    if (firstH2) root.style.setProperty("--h2-h", firstH2.offsetHeight + "px");
  }
  function stuck() { return jump.offsetHeight + (firstH2 ? firstH2.offsetHeight : 0); }
  measure();
  let lastWidth = window.innerWidth;
  window.addEventListener("resize", () => {
    measure();
    if (selected && window.innerWidth !== lastWidth) place(selected);
    lastWidth = window.innerWidth;
  });

  const spy = [...jump.querySelectorAll("a")].map((a) => ({ a, target: document.getElementById(a.hash.slice(1)) }));
  let spyFrame = 0;
  function updateSpy() {
    spyFrame = 0;
    const line = stuck() + 8;
    let current = null;
    for (const s of spy) if (s.target && s.target.getBoundingClientRect().top <= line) current = s;
    for (const s of spy) s.a.classList.toggle("active", s === current);
    if (current) {
      const a = current.a;
      if (a.offsetLeft < jump.scrollLeft || a.offsetLeft + a.offsetWidth > jump.scrollLeft + jump.clientWidth) {
        jump.scrollTo({ left: a.offsetLeft - 16, behavior: "smooth" });
      }
    }
  }
  window.addEventListener("scroll", () => { if (!spyFrame) spyFrame = requestAnimationFrame(updateSpy); }, { passive: true });
  updateSpy();

  function select(entry, scroll) {
    if (selected) selected.tile.classList.remove("selected");
    selected = entry;
    if (!entry) {
      generation++;
      detail.hidden = true;
      detail.remove();
      detailArt.replaceChildren();
      return;
    }
    entry.tile.classList.add("selected");
    show(entry).then(() => {
      if (selected !== entry || !scroll) return;
      if (scroll === "start") entry.tile.scrollIntoView({ block: "start" });
      else {
        const r = entry.tile.getBoundingClientRect(), d = detail.getBoundingClientRect();
        const vh = document.documentElement.clientHeight;
        const by = Math.min(d.bottom - vh + 12, r.top - (stuck() + 12));
        if (by > 0) window.scrollBy({ top: by, behavior: "smooth" });
      }
    });
  }

  function fromHash(scroll) {
    let id = "";
    try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { /* a malformed hash selects nothing */ }
    const entry = byId.get(id);
    if (entry) { if (entry !== selected) select(entry, scroll); }
    else if (!location.hash && selected) select(null);
  }
  window.addEventListener("hashchange", () => fromHash("nearest"));
  fromHash("start");

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && selected) closeButton.click();
  });
})();
