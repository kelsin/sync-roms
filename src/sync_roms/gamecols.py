"""Name, System and Year columns for game lists: cells, sort values and the poll that fills in release years as each
system's scraped metadata arrives."""
import os

from . import gamemeta, names, picker, store

NO_YEAR = "  —"


class GameColumns:
    """rows: (system bucket, title, bucket key or None) per list row. A None key is a save's game: its year is that of
    the one metadata entry whose ROM file stem equals the title. extra_values(i, col_id): sort values of the caller's
    own columns (extra_columns, shown after Year; lead_columns, shown between Name and System). display: the Name
    sort follows names.display of a row's key (what game lists show, so it changes with N and E), else the title;
    False for a list that labels its rows otherwise."""

    def __init__(self, rows, extra_columns=(), extra_values=None, lead_columns=(), display=True):
        short = {s["bucket"]: store.short_name(s) for s in store.repo_json("systems")}
        self.rows, self.extra_columns, self.extra_values = list(rows), list(extra_columns), extra_values
        self.lead_columns, self.display = list(lead_columns), display
        self.systems = [short.get(bucket, bucket) for bucket, _, _ in self.rows]
        self.names = {}  # (names.SHOW_FILES, names.SHOW_EXT) -> each row's Name sort key in that mode
        self.casefolded = [s.casefold() for s in self.systems]
        self.years = [None] * len(self.rows)
        self.shown = None  # the extras lists handed to filter_list, which poll updates in place
        self.pending = {}  # system bucket -> its Metadata, until its answer has arrived
        self.by_bucket = {}  # system bucket -> the indexes of its rows
        for i, (bucket, _, _) in enumerate(self.rows):
            if not bucket:  # a row with no known system (no metadata to read)
                continue
            self.by_bucket.setdefault(bucket, []).append(i)
            if bucket not in self.pending:
                self.pending[bucket] = gamemeta.Metadata(bucket)
        self.poll()

    def poll(self, then=None):
        """Take the metadata that has arrived since the last call (nothing to do once every system has answered), then
        call then. Whether anything shown changed, as filter_list's poll returns it: True when a year came in, else
        what then returned (None: it may have changed), else False."""
        changed = False
        for bucket, meta in list(self.pending.items()):
            index = meta.get()
            if index is gamemeta.LOADING:
                continue
            del self.pending[bucket]
            if index and self.fill(bucket, index):
                changed = True
        got = then() if then else False
        return True if changed else got

    def fill(self, bucket, index):
        """Fill in the years of bucket's rows from its metadata index. Whether any row got one."""
        filled = False
        stems = None  # ROM file stem -> [years of the paths with it]; only built when a save's game needs it
        for i in self.by_bucket.get(bucket, ()):
            _, title, key = self.rows[i]
            if key is not None:
                year = next(iter(index.get(key, {}).get("year", ())), None)
            else:
                if stems is None:
                    stems = {}
                    for path, fields in index.items():
                        stems.setdefault(os.path.splitext(os.path.basename(path))[0], []).append(next(iter(fields.get("year", ())), None))
                found = stems.get(title, [])
                year = found[0] if len(found) == 1 else None
            if year:
                filled = True
                self.years[i] = year
                if self.shown is not None:
                    self.shown[i][len(self.lead_columns) + 1] = (f"  {year}", "dim")
        return filled

    def cells(self, i):
        year = self.years[i]
        return [("  " + self.systems[i], "dim"), (f"  {year}" if year else NO_YEAR, "dim")]

    def sort_value(self, i, col_id):
        if col_id == "name":
            return self.name_keys()[i]
        if col_id == "system":
            return self.casefolded[i] or None  # a row with no known system sorts last
        if col_id == "year":
            return self.years[i]
        return self.extra_values(i, col_id) if self.extra_values else None

    def name_keys(self):
        """Each row's Name sort key in the current names mode, worked out once per mode."""
        mode = (names.SHOW_FILES, names.SHOW_EXT)
        if mode not in self.names:
            self.names[mode] = [store.sort_key(names.display(key) if key and self.display else title)
                                for _, title, key in self.rows]
        return self.names[mode]

    def kwargs(self, extras=None, poll=None, lead=None):
        """filter_list's columns, extras, sort, sort_value and poll arguments. lead: each row's lead_columns cells."""
        self.shown = [(list(lead[i]) if lead else []) + self.cells(i) + (list(extras[i]) if extras else [])
                      for i in range(len(self.rows))]
        return {"columns": [picker.Column("name", "Name", True), *self.lead_columns,
                            picker.Column("system", "System", True, searchable=True),
                            picker.Column("year", "Year", True), *self.extra_columns],
                "extras": self.shown, "sort": picker.GAMES_SORT, "sort_value": self.sort_value,
                "poll": lambda: self.poll(poll)}
