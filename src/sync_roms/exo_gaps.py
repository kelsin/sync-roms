"""`exo gaps`: what a stored eXo torrent lists that storage lacks, holds at another size, or no longer has a file for,
and the game zips of the torrent that share one storage name."""
from . import exo_plan, exo_torrent, ignore, s3, ui


def _section(title, items):
    print(f"\n{title}: {ui.bold(str(len(items)))}")
    ui.print_head(items, 10, indent=5, paint=ui.yellow)


def gaps_command(args):
    torrent = exo_torrent.resolve(args.torrent)
    try:
        listing, manifest, others = exo_plan.load_state(torrent)
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)
    p = exo_plan.plan(torrent, listing, manifest, others, ignore.keys())
    sections = (("Missing games", [g[3] for g in p.games if g[3] not in p.changed]),
                ("Different size", sorted(g[3] for g in p.games + p.files if g[3] in p.changed)),
                ("Missing files", [f[3] for f in p.files if f[3] not in p.changed]),
                ("Would be deleted", p.deletions),
                ("Name collisions, only the first imported", [f"{a} and {b}" for a, b in exo_plan.collisions(torrent)]))
    found = 0
    for title, items in sections:
        _section(title, items)
        found += len(items)
    if not found:
        print(ui.green("\nNo gaps ✨"))
    return 1 if found else 0
