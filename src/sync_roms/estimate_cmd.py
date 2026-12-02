"""`sync-roms estimate`: pick systems and see what their ROMs, scrapes and BIOS add up to. Read-only."""
from . import estimate, picker, runtime, s3, store, ui, usersettings
from .cardedit import SIZING, size_text

GROUP_KEYS = {"D": "d", "C": "c", "R": "r", "H": "h", "M": "m", "P": "p", "E": "e"}  # hotkey -> estimate.GROUPS key
BELOW_KEY, ALL_KEY, NONE_KEY = "B", "A", "N"
MEDIA = {"disc": "💿", "cartridge": "🎮"}
KEY_HELP = [("D C R H M P E", "toggle dual screen, disc, cartridge, handheld, arcade, computer, engine systems"),
            ("2-8", "toggle that generation"), ("B", "toggle this row's generation and below"),
            ("A / N", "all / no systems"), ("Space", "toggle one system"), ("Enter", "print the summary"),
            ("Esc", "quit")]
HINT = "? help · Space toggle · D dual · C disc · R cartridge · H handheld · M arcade · P computers · E engines · 2-8 generation · B and below · A all · N none · Enter done"


def size(usage):
    return (SIZING if usage.partial and not usage.bytes else size_text(usage.bytes)) + ("+" if usage.partial and usage.bytes else "")


def summary(layout, systems, usages, enabled):
    """The result as plain data: the enabled systems with their sizes, each group's subtotal and the total."""
    dual = estimate.dual_screen_ids()
    chosen = [s for s in systems if s["bucket"] in enabled]

    def part(usage):
        return {"bytes": usage.bytes, "files": usage.count, "partial": usage.partial}

    groups = {label: part(estimate.total(usages, {s["bucket"] for s in chosen if pred(s, dual)}, systems))
              for _, label, pred in estimate.GROUPS}
    return {"layout": layout, "systems": [{"id": s["bucket"], "name": store.short_name(s), **part(usages[s["bucket"]])}
                                          for s in chosen],
            "groups": groups, "total": part(estimate.total(usages, enabled, systems))}


def show(data):
    ui.table([(s["name"], size(usage_of(s))) for s in data["systems"]], ("System", "Size"))
    for label, g in data["groups"].items():
        print(f"{label}: {size(usage_of(g))}")
    t = data["total"]
    print(f"Total: {len(data['systems'])} systems · {size(usage_of(t))}")


def usage_of(d):
    return estimate.Usage(d["bytes"], d["files"], d["partial"])


def rows(systems, usages, dual):
    labels, extras = [], []
    for s in systems:
        labels.append(store.short_name(s))
        usage = usages[s["bucket"]]
        extras.append([(f"  {MEDIA.get(s.get('media'), '  ')}", "dim"),
                       (f"  {'📱' if s.get('portable') else '  '}", "dim"),
                       (f"  {'🪟' if s['bucket'] in dual else '  '}", "dim"),
                       (f"  gen {s['generation']}" if "generation" in s else "  ", "dim"),
                       (f"  {size(usage)}", "cyan")])
    return labels, extras


def choose(layout, systems, usages):
    """The enabled bucket ids when Enter ends the screen, None on Esc."""
    dual = estimate.dual_screen_ids()
    labels, extras = rows(systems, usages, dual)
    buckets = [s["bucket"] for s in systems]
    gens = {str(g): g for g in estimate.generations(systems)}
    groups = {k: next(p for gk, _, p in estimate.GROUPS if gk == v) for k, v in GROUP_KEYS.items()}
    session = {"sel": [True] * len(systems)}

    def status(states):
        on = {b for b, st in zip(buckets, states) if st}
        t = estimate.total(usages, on, systems)
        return f"{len(on)} systems · {size(t)}" + (" (partial: sizes still unknown)" if t.partial else "")

    while True:
        result = picker.filter_list(f"Estimate · {store.repo_json('layouts')[layout]['label']}", labels, multi=True,
                                    extras=extras, status=status, hint=HINT, key_help=KEY_HELP, session=session,
                                    esc_asks=False, diff_marks=False,
                                    hotkeys=(*groups, *gens, BELOW_KEY, ALL_KEY, NONE_KEY))
        if result is None:
            return None
        if not isinstance(result, tuple):
            return {b for b, st in zip(buckets, result) if st}
        key, row = result
        on = {b for b, st in zip(buckets, session["sel"]) if st}
        if key in groups:
            on = estimate.toggle_group(on, systems, lambda s, p=groups[key]: p(s, dual))
        elif key in gens:
            on = estimate.toggle_generation(on, systems, gens[key])
        elif key == BELOW_KEY and row is not None and "generation" in systems[row]:
            on = estimate.toggle_generation(on, systems, systems[row]["generation"], "below")
        elif key == ALL_KEY:
            on = set(buckets)
        elif key == NONE_KEY:
            on = set()
        session["sel"] = [b in on for b in buckets]


def estimate_cmd(args):
    usersettings.load_settings()  # reads settings only: this command never asks for or saves storage
    usersettings.apply_settings()
    if not (runtime.BUCKET or runtime.ROOT):
        ui.fail("no storage configured: set ROMS_ROOT/ROMS_BUCKET or run `sync-roms config set root DIR`", 3)
    if problem := s3.root_problem():
        ui.fail(problem, 3)
    if args.json:  # the JSON document is all that reaches stdout
        ui.set_output(True, ui.VERBOSE)
    layouts = store.repo_json("layouts")
    layout = args.layout
    if layout is None:
        ui.require_terminal("pick a firmware", "--layout ID")
        if args.json:
            ui.fail("--json needs --layout ID", 2)
        layout = picker.pick_layout(layouts, next(iter(layouts)))
        if layout is None:
            return 0
    if layout not in layouts:
        ui.fail(f"Unknown layout {layout!r} (known: {', '.join(layouts)})", 2)
    systems = estimate.systems_for(layout)
    usages = estimate.sizes(layout, systems)
    enabled = {s["bucket"] for s in systems}
    if ui.has_terminal() and not args.json:
        enabled = choose(layout, systems, usages)
        if enabled is None:
            return 0
    data = summary(layout, systems, usages, enabled)
    if args.json:
        ui.emit_json(data)
    else:
        show(data)
    return 0
