import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401

from sync_roms import commands  # noqa: E402

WIKI = os.path.join(os.path.dirname(__file__), "..", "wiki")


def pages():
    """The wiki's page files, sorted by name."""
    return sorted(n for n in os.listdir(WIKI) if n.endswith(".md"))


def wiki_text():
    parts = []
    for name in pages():
        with open(os.path.join(WIKI, name), encoding="utf-8") as f:
            parts.append(f.read())
    return "\n\n".join(parts)


def outside_code(text):
    """The text without fenced code blocks."""
    return re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)


def slugs(page_text):
    """GitHub's heading anchors for a page."""
    found = set()
    for heading in re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", outside_code(page_text), re.M):
        heading = heading.replace("`", "").lower()
        found.add(re.sub(r"[^\w\s-]", "", heading).replace(" ", "-"))
    return found


def readme_flags():
    """The flags in the first column of the Options table."""
    text = wiki_text()
    table = text.split("### Options", 1)[1].split("| Environment variable", 1)[0]
    found = set()
    for row in re.findall(r"^\| (.+?) \|", table, re.M):
        found.update(re.findall(r"`(-{1,2}[\w-]+)", row))
    return found


class WikiOptions(unittest.TestCase):
    def test_options_table_matches_parser(self):
        parser, readme = set(commands.all_flags()), readme_flags()
        self.assertEqual(sorted(parser - readme), [], "flags missing from the wiki Options table")
        self.assertEqual(sorted(readme - parser), [], "wiki Options flags the parser doesn't accept")


class WikiCommands(unittest.TestCase):
    def rows(self):
        table = wiki_text().split("| Command | Does | Aliases |", 1)[1].split("\n\n", 1)[0]
        return [[c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))] for line in table.splitlines()[2:]]

    def test_commands_table_aliases_match(self):
        from sync_roms import cli
        found, names = {}, set()
        for cells in self.rows():
            self.assertEqual(len(cells), 3, cells[0])
            word = re.findall(r"`([\w-]+)", cells[0])[0]
            names.add(word)
            for alias in re.findall(r"`([\w-]+)`", cells[-1]):
                found[alias] = word
        self.assertEqual(found, cli.ALIASES)
        self.assertEqual(sorted(set(cli.SUBCOMMANDS) - names), [], "commands missing from the wiki Commands table")


class WikiLayouts(unittest.TestCase):
    def test_layouts_table_and_saves_table_name_every_layout(self):
        text = wiki_text()
        with open(os.path.join(os.path.dirname(__file__), "..", "src", "sync_roms", "data", "layouts.json")) as f:
            layouts = json.load(f)
        firmware = text.split("| Firmware | ROMs / BIOS folders", 1)[1].split("\n\n", 1)[0]
        saves = text.split("| Layout | RetroArch folder", 1)[1].split("\n\n", 1)[0]
        scrape = text.split("| Firmware | Media | Metadata", 1)[1].split("\n\n", 1)[0]
        for name in layouts:
            with self.subTest(name=name):
                self.assertIn(f"`{name}`", firmware)
                self.assertIn(f"`{name}`", saves)
                self.assertIn(f"`{name}`", scrape)


class WikiSettings(unittest.TestCase):
    def test_config_set_names_every_setting(self):
        from sync_roms import cli
        text = wiki_text()
        section = text.split("### Settings (`config`)", 1)[1].split("\n## ", 1)[0]
        for name in commands.CONFIG_KINDS:
            with self.subTest(name=name):
                self.assertIn(f"`{name}`", section)
                self.assertIn(name, cli.TOPICS["config"])


LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


class WikiLinks(unittest.TestCase):
    def test_every_link_resolves(self):
        texts = {}
        for name in pages():
            with open(os.path.join(WIKI, name), encoding="utf-8") as f:
                texts[name[:-3]] = f.read()
        for page, text in texts.items():
            for target in LINK.findall(outside_code(text)):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                dest, _, anchor = target.partition("#")
                dest = dest or page
                with self.subTest(page=page, target=target):
                    self.assertIn(dest, texts, f"{page} links to a missing page: {target}")
                    if anchor:
                        self.assertIn(anchor, slugs(texts[dest]), f"{page} links to a missing heading: {target}")

    def test_sidebar_lists_every_page(self):
        for name in ("Home.md", "_Sidebar.md"):
            self.assertTrue(os.path.exists(os.path.join(WIKI, name)), f"wiki/{name} is missing")
        with open(os.path.join(WIKI, "_Sidebar.md"), encoding="utf-8") as f:
            targets = {t.partition("#")[0] for t in LINK.findall(f.read())}
        for name in pages():
            page = name[:-3]
            if page != "_Sidebar":
                with self.subTest(page=page):
                    self.assertIn(page, targets, f"_Sidebar.md doesn't link to {page}")


if __name__ == "__main__":
    unittest.main()
