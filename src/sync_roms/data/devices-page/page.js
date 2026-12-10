"use strict";
(function () {
  const data = JSON.parse(document.getElementById("page-data").textContent || "{}");
  const devices = data.devices || [];
  const layouts = data.layouts || {};
  const tiers = data.tiers || [];
  const tierName = Object.fromEntries(tiers.map((t) => [t.id, t.label]));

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
  const q = document.getElementById("q");
  const firmware = document.getElementById("firmware");
  const tier = document.getElementById("tier");
  const flag = document.getElementById("flag");
  const list = document.getElementById("list");
  option(firmware, "", "All firmwares");
  for (const id of Object.keys(layouts)) option(firmware, id, layouts[id]);
  option(tier, "", "All tiers");
  for (const t of tiers) option(tier, t.id, t.label);
  option(flag, "", "Any flags");
  const flagNames = [...new Set(devices.flatMap((d) => d.flags))].sort();
  for (const f of flagNames) option(flag, f, f);

  function screens(d) {
    return d.screen + (d.resolution ? " " + d.resolution : "") + (d.screen2 ? " + " + d.screen2 + (d.resolution2 ? " " + d.resolution2 : "") : "");
  }
  function kv(dl, key, value) {
    dl.append(el("dt", "", key), el("dd", "", value));
  }
  const rows = devices.map((d) => {
    const row = el("details", "row");
    row.id = d.id;
    const sum = el("summary");
    sum.append(el("span", "name", d.name), el("span", "meta", d.soc), el("span", "meta", screens(d)));
    for (const f of d.flags) sum.append(el("span", "badge", f));
    row.append(sum);
    const body = el("div", "body");
    const dl = el("dl", "kv");
    kv(dl, "SoC", d.soc || "-");
    kv(dl, "Screen", d.screen + (d.resolution ? " (" + d.resolution + ")" : ""));
    if (d.screen2) kv(dl, "Second screen", d.screen2 + (d.resolution2 ? " (" + d.resolution2 + ")" : ""));
    kv(dl, "Firmwares", d.firmwares.map((f) => layouts[f] || f).join(", "));
    kv(dl, "Tier", tierName[d.tier] || d.tier || "-");
    body.append(dl);
    if (d.note) body.append(el("p", "", d.note));
    body.append(el("h3", "", "Recommended systems (" + d.systems.length + ")"));
    const chips = el("ul", "chips");
    for (const s of d.systems) {
      const li = el("li");
      const a = el("a", "chip" + (s.match ? " match" : ""), s.name);
      a.href = "/systems/#" + encodeURIComponent(s.id);
      li.append(a);
      chips.append(li);
    }
    body.append(chips);
    row.append(body);
    list.append(row);
    const text = [d.name, d.soc, d.screen, d.screen2 || "", d.resolution, d.id, d.flags.join(" "),
      d.systems.map((s) => s.name).join(" ")].join(" ").toLowerCase();
    return { d, row, text };
  });

  function apply() {
    const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const r of rows) {
      const ok = words.every((w) => r.text.includes(w)) &&
        (!firmware.value || r.d.firmwares.includes(firmware.value)) &&
        (!tier.value || r.d.tier === tier.value) &&
        (!flag.value || r.d.flags.includes(flag.value));
      r.row.hidden = !ok;
      if (ok) shown++;
    }
    document.getElementById("count").textContent = shown + " of " + rows.length;
    document.getElementById("empty").hidden = shown > 0;
  }
  for (const c of [q, firmware, tier, flag]) c.addEventListener(c === q ? "input" : "change", apply);
  apply();

  function fromHash() {
    let id = "";
    try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { /* a malformed hash selects nothing */ }
    const r = rows.find((x) => x.d.id === id);
    if (!r) return;
    r.row.hidden = false;
    r.row.open = true;
    r.row.scrollIntoView({ block: "start" });
  }
  window.addEventListener("hashchange", fromHash);
  fromHash();
  for (const r of rows) {
    r.row.addEventListener("toggle", () => {
      if (r.row.open && location.hash.slice(1) !== r.d.id) history.replaceState(null, "", "#" + r.d.id);
    });
  }
})();
