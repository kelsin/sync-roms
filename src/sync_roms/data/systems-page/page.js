"use strict";
(function () {
  const data = JSON.parse(document.getElementById("page-data").textContent || "{}");
  const systems = data.systems || [];
  const layouts = data.layouts || {};

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function option(select, value, text) {
    const o = el("option", "", text);
    o.value = value;
    select.append(o);
  }
  const MEDIA = { cartridge: "Cartridge", disc: "Disc", other: "Other" };
  const KIND = { arcade: "Arcade", computer: "Computer", engine: "Engine" };
  function genOf(s) { return s.generation ? "gen-" + s.generation : s.kind || "none"; }
  function genLabel(s) { return s.generation ? "Generation " + s.generation : KIND[s.kind] || ""; }

  const q = document.getElementById("q");
  const company = document.getElementById("company");
  const media = document.getElementById("media");
  const gen = document.getElementById("gen");
  const portable = document.getElementById("portable");
  const list = document.getElementById("list");
  const jump = document.getElementById("jump");
  const companies = [...new Set(systems.map((s) => s.company))];
  option(company, "", "All companies");
  for (const c of companies) option(company, c, c || "(none)");
  option(media, "", "Any medium");
  for (const m of [...new Set(systems.map((s) => s.media))]) option(media, m, MEDIA[m] || m);
  option(gen, "", "Any generation or kind");
  for (let g = 1; g <= 9; g++) if (systems.some((s) => s.generation === g)) option(gen, "gen-" + g, "Generation " + g);
  for (const k of Object.keys(KIND)) if (systems.some((s) => s.kind === k)) option(gen, k, KIND[k]);
  option(portable, "", "Portable or not");
  option(portable, "yes", "Portable");
  option(portable, "no", "Not portable");

  function kv(dl, key, value) {
    const dd = el("dd");
    if (value instanceof Node) dd.append(value); else dd.textContent = value;
    dl.append(el("dt", "", key), dd);
  }
  function paths(items) {
    const ul = el("ul", "chips");
    for (const p of items) ul.append(el("li", "chip", p));
    return ul;
  }

  const groups = [];
  const rows = [];
  for (const c of companies) {
    const h2 = el("h2", "", c || "Other");
    h2.id = "company-" + (c || "other").toLowerCase().replace(/[^a-z0-9]+/g, "-");
    list.append(h2);
    const group = { h2, rows: [], company: c };
    groups.push(group);
    const link = el("a", "", c || "Other");
    link.href = "#" + h2.id;
    jump.append(link);
    for (const s of systems.filter((x) => x.company === c)) {
      const row = el("details", "row");
      row.id = s.id;
      const sum = el("summary");
      sum.append(el("span", "name", s.name));
      if (s.short && s.short !== s.name) sum.append(el("span", "meta", s.short));
      sum.append(el("span", "meta", [MEDIA[s.media] || s.media, genLabel(s), s.ratio].filter(Boolean).join(" · ")));
      if (s.portable) sum.append(el("span", "badge", "Portable"));
      row.append(sum);
      const body = el("div", "body");
      const dl = el("dl", "kv");
      kv(dl, "Id", s.id);
      kv(dl, "Medium", MEDIA[s.media] || s.media);
      if (genLabel(s)) kv(dl, s.generation ? "Generation" : "Kind", genLabel(s));
      if (s.ratio) kv(dl, "Screen ratio", s.ratio);
      if (s.screenscraper) kv(dl, "ScreenScraper id", String(s.screenscraper));
      if (s.chd) kv(dl, "Disc images", "converted with the " + s.chd + " mode");
      body.append(dl);
      body.append(el("h3", "", "ROM folder per firmware"));
      const fl = el("dl", "kv");
      for (const id of Object.keys(layouts)) {
        const v = s.folders[id];
        const dd = v ? v : el("span", "null", "not supported");
        kv(fl, layouts[id], dd);
      }
      body.append(fl);
      const b = s.bios;
      if (b.files.length || b.rom_files.length || b.cores.length || b.note) {
        body.append(el("h3", "", "BIOS and cores"));
        if (b.files.length) { body.append(el("p", "", "BIOS files:")); body.append(paths(b.files)); }
        if (b.rom_files.length) { body.append(el("p", "", "BIOS copied into the ROM folder:")); body.append(paths(b.rom_files)); }
        if (b.cores.length) { body.append(el("p", "", "Libretro cores:")); body.append(paths(b.cores)); }
        if (b.note) body.append(el("p", "", b.note));
      }
      body.append(el("h3", "", "Recommended on " + s.devices.length + (s.devices.length === 1 ? " device" : " devices")));
      const chips = el("ul", "chips");
      for (const d of s.devices) {
        const li = el("li");
        const a = el("a", "chip", d.name);
        a.href = "/devices/#" + encodeURIComponent(d.id);
        li.append(a);
        chips.append(li);
      }
      body.append(chips);
      row.append(body);
      list.append(row);
      group.rows.push(row);
      const text = [s.name, s.short, s.id, s.company, s.ratio, s.bios.cores.join(" "), s.bios.files.join(" "), genLabel(s)]
        .join(" ").toLowerCase();
      rows.push({ s, row, text, group });
    }
  }

  function apply() {
    const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const r of rows) {
      const ok = words.every((w) => r.text.includes(w)) &&
        (!company.value || r.s.company === company.value) &&
        (!media.value || r.s.media === media.value) &&
        (!gen.value || genOf(r.s) === gen.value) &&
        (!portable.value || r.s.portable === (portable.value === "yes"));
      r.row.hidden = !ok;
      if (ok) shown++;
    }
    for (const g of groups) g.h2.hidden = g.rows.every((row) => row.hidden);
    document.getElementById("count").textContent = shown + " of " + rows.length;
    document.getElementById("empty").hidden = shown > 0;
  }
  for (const c of [q, company, media, gen, portable]) c.addEventListener(c === q ? "input" : "change", apply);
  apply();

  function fromHash() {
    let id = "";
    try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { /* a malformed hash selects nothing */ }
    const r = rows.find((x) => x.s.id === id);
    if (!r) return;
    r.row.hidden = false;
    r.group.h2.hidden = false;
    r.row.open = true;
    r.row.scrollIntoView({ block: "start" });
  }
  window.addEventListener("hashchange", fromHash);
  fromHash();
  for (const r of rows) {
    r.row.addEventListener("toggle", () => {
      if (r.row.open && location.hash.slice(1) !== r.s.id) history.replaceState(null, "", "#" + r.s.id);
    });
  }
})();
