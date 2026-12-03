"""What names a game of an eXo pack that a torrent renamed or dropped: carried to the new zip or removed."""
import os

from . import bbs, ignore, inventory, s3, scrape_plan, scrape_state, tags, ui, upload


def carry(bucket, renames):
    """Move the references of each renamed zip ((old, new) file names in bucket) to its new name, and its ignore entry."""
    upload.move_references(bucket, renames)
    try:
        ignored = {old for old, _ in renames if ignore.is_ignored(f"{bucket}/{old}")}
        if ignored:
            ignore.add({bucket: [new for old, new in renames if old in ignored]})
            ignore.remove({bucket: sorted(ignored)})
    except (*s3.ERRORS, ValueError) as e:
        ui.warn(f"Couldn't move the ignore entries of the renamed ROMs ({e}); they still name the old file names")


def drop(bucket, files):
    """Remove the references of each dropped zip (file names in bucket): tags, card picks, collections and surprise
    history, metadata entries, scraped media, scrape state and ignore entries. A step that fails only warns."""
    files = list(files)
    keys = {f"{bucket}/{f}" for f in files}
    stem = lambda p: os.path.splitext(p)[0]  # noqa: E731

    def metadata():
        meta = scrape_plan.load_metadata(bucket, fresh=True)
        gone = [f for f in files if f in meta]
        for f in gone:
            del meta[f]
        if gone:
            s3.put_text(scrape_plan.metadata_key(bucket), scrape_plan.dump_json(meta))

    def media():
        """Media are named after the ROM's stem: a stem another ROM still has stays."""
        others = {stem(k[len(bucket) + 1:]) for k in inventory.files(bucket + "/", sizes=False) if k not in keys}
        stems = {stem(f) for f in files} - others
        found = [k for k in inventory.files(f"{scrape_plan.SCRAPES}/{bucket}/", sizes=False)
                 if (entry := scrape_plan.media_entry(k)) and entry[0] in stems]
        if found and s3.delete_keys(found):
            ui.warn("Some scraped media of the dropped ROMs weren't deleted; `sync-roms scrape clean` removes them")

    def state():
        for f in files:
            scrape_state.forget_match(bucket, f)
            scrape_state.forget_hashes(bucket, f)
            scrape_state.mark_nomedia(bucket, f, ())
        scrape_state.clear_reviewed(keys)
        scrape_state.flush()

    for what, step in (("tags", lambda: tags.forget_many(keys)),
                       ("card picks, collections and surprise history", lambda: bbs.drop_references(keys)),
                       ("metadata", metadata), ("scraped media", media), ("scrape state", state),
                       ("ignore entries", lambda: ignore.remove({bucket: files}))):
        try:
            step()
        except (*s3.ERRORS, ValueError) as e:
            ui.warn(f"Couldn't remove the {what} of the dropped ROMs ({e}); they still name the old file names")
