"""Pure logic of `sync-roms estimate`: which systems a layout syncs, their sizes as full systems, toggling groups of
systems and the total of the enabled ones. Read-only: sizes come from the storage cache through budget."""
from . import budget, inventory, portmaster, store

Usage = budget.Usage

GROUPS = [
    ("d", "Dual screen", lambda s, dual: s["bucket"] in dual),
    ("c", "Disc", lambda s, dual: s.get("media") == "disc"),
    ("r", "Cartridge", lambda s, dual: s.get("media") == "cartridge"),
    ("h", "Handheld", lambda s, dual: bool(s.get("portable"))),
    ("m", "Arcade", lambda s, dual: s.get("kind") == "arcade"),
    ("p", "Computers", lambda s, dual: s.get("kind") == "computer"),
    ("e", "Engines", lambda s, dual: s.get("kind") == "engine"),
]


def dual_screen_ids():
    return set(store.repo_json("ratio-systems")["dual_screen"])


def generations(systems):
    """The generations (ints) the systems have, sorted."""
    return sorted({s["generation"] for s in systems if "generation" in s})


def _toggle(enabled, buckets):
    buckets = set(buckets)
    return set(enabled) - buckets if buckets and buckets <= set(enabled) else set(enabled) | buckets


def toggle_group(enabled, systems, predicate):
    """enabled with every system the predicate matches switched off when all of them are on, else all switched on."""
    return _toggle(enabled, (s["bucket"] for s in systems if predicate(s)))


def toggle_generation(enabled, systems, gen, mode=None):
    """toggle_group for the systems of generation gen. mode "below" toggles generation gen and below instead."""
    if mode == "below":
        return _toggle(enabled, at_or_below(systems, gen))
    return _toggle(enabled, (s["bucket"] for s in systems if s.get("generation") == gen))


def at_or_below(systems, gen):
    """Bucket ids of the systems of generation gen or lower."""
    return {s["bucket"] for s in systems if "generation" in s and s["generation"] <= gen}


def systems_for(layout):
    """The systems a Full card on the layout syncs (a folder in the layout, not spruce's port zips), by company then name.
    With no layout, every system in systems.json (ports too)."""
    if layout is None:
        return sorted(store.repo_json("systems"), key=store.system_sort_key)
    return sorted((s for s in store.repo_json("systems")
                   if store.system_applies(s, None, layout) and not portmaster.skip(s, layout)),
                  key=store.system_sort_key)


def sizes(layout, systems):
    """{bucket: budget.Usage} of each system as a full system on the layout (its own BIOS included), partial while
    its sizes aren't cached."""
    if layout is None:
        return {s["bucket"]: everything(s) for s in systems}
    card = {"layout": layout, "games": {}}
    return {s["bucket"]: budget.full_usage(card, s) for s in systems}


def everything(system):
    """Usage of every file in the system's storage folder and every file in its scrapes folder, plus its own BIOS;
    partial while either listing isn't cached."""
    bucket = system["bucket"]
    roms = inventory.cached(f"{bucket}/")
    scrapes = inventory.cached(f"scrapes/{bucket}/")
    bios = budget.bios_usage([system])
    parts = [p for p in (roms, scrapes) if p is not None]
    return Usage(sum(sum(p.values()) for p in parts) + bios.bytes, sum(len(p) for p in parts),
                 roms is None or scrapes is None or bios.partial)


def total(usages, enabled, systems):
    """The Usage of the enabled systems as full systems, each BIOS file once, as budget.card_usage totals them."""
    chosen = [s for s in systems if s["bucket"] in enabled and s["bucket"] in usages]
    own = sum(budget.bios_usage([s]).bytes for s in chosen)
    bios = budget.bios_usage([s for s in chosen if budget.picked(usages[s["bucket"]])])
    parts = [usages[s["bucket"]] for s in chosen]
    return Usage(sum(p.bytes for p in parts) - own + bios.bytes, sum(p.count for p in parts),
                 bios.partial or any(p.partial for p in parts))
