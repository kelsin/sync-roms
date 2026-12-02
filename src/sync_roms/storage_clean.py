"""`sync-roms storage clean`: delete the macOS litter (._ AppleDouble files, .DS_Store) from storage."""
from . import inventory, s3, ui


def clean_command(args):
    print(ui.bold("🧹 Clean macOS files from storage") + ui.dim(f"  {s3.access(True)}"))
    print("📏 Listing every file in storage...")
    try:
        keys = inventory.litter()
    except s3.ERRORS as e:
        ui.fail(f"Couldn't read storage: {e}", 3)
    if not keys:
        print(ui.green("Nothing to clean ✨"))
        return 0
    print(f"{len(keys):,} macOS file(s) (._ AppleDouble files and .DS_Store)")
    if args.dry_run:
        ui.print_head(keys, len(keys), indent=5)
        print(ui.yellow("\n🧪 Dry run — nothing deleted"))
        return 0
    ui.print_head(keys, 10, indent=5)
    question = f"Delete {len(keys)} macOS file(s) from {s3.location()}?"
    if ui.ASSUME_YES:
        print(f"{question} (--yes)")
    else:
        if not ui.has_terminal():
            ui.fail("Pass --yes to delete without a terminal to confirm on", 2)
        if not ui.confirm(question):
            print(ui.yellow("↩️  Keeping everything"))
            return 0
    deleted = []
    try:
        errors = s3.delete_keys(keys, deleted)
    except s3.ERRORS as e:
        ui.fail(f"{e} (deleted {len(deleted):,} of {len(keys):,} before it)", 3)
    for e in errors[:10]:
        ui.failure(ui.red(f"  ❌ {e.get('Key')}: {e.get('Message') or e.get('Code')}"))
    if len(errors) > 10:
        ui.failure(ui.red(f"  … and {len(errors) - 10} more"))
    print(ui.green(f"\n🎉 Deleted {len(keys) - len(errors):,}") if not errors
          else ui.red(f"\n⚠️  Deleted {len(keys) - len(errors):,}, {len(errors):,} failed"))
    return 1 if errors else 0
