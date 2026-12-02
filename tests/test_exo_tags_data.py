"""The shape of data/exo-tags.json, the eXo series and genre to tag mapping."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402,F401
from sync_roms import store  # noqa: E402

SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# The existing tag ids the mapping uses, copied once from the real tags.json; catches typos.
KNOWN_EXISTING = {
    "3d-fighters", "adult", "adventure", "anime-manga", "arcade-brawlers", "barbie", "baseball", "basketball",
    "batman", "bomberman", "boxing-wrestling", "breakout", "bubble-bobble", "cabal-style", "casino-pachinko",
    "castlevania", "cinematic-platformers", "city-tycoon", "comics", "contra", "detective-mystery", "disney",
    "donkey-kong", "doom-id-tech", "duke-nukem-build-engine", "dungeons-dragons", "educational", "extreme-sports",
    "falling-block", "fifa", "fighting", "fishing-hunting", "flight-combat", "fmv-shooters", "football", "formula-1",
    "fps", "god-games-evolution", "golf-tennis", "grand-theft-auto", "hidden-object", "hockey", "indiana-jones",
    "james-bond-007", "kart-racers", "kids-tv", "koei", "konami", "light-gun", "lode-runner", "looney-tunes",
    "mahjong-board-games", "mario", "marvel", "maze", "mecha", "mega-man", "metal-gear", "mortal-kombat",
    "motorcycle", "movies-tv", "namco", "nascar", "nba", "need-for-speed", "nfl", "nhl", "nickelodeon",
    "nobunaga-s-ambition", "olympic-multi-event", "pac-man", "pang", "pinball", "pitfall", "platformers",
    "point-and-click", "puzzle", "quiz-game-shows", "racing", "rail-shooters", "rayman", "real-time-strategy",
    "roguelikes", "romance-of-the-three-kingdoms", "rpg", "sega", "shmups", "simulation", "soccer", "spider-man",
    "sports", "star-trek", "star-wars", "stealth", "strategy-tactics", "street-fighter", "taito",
    "teenage-mutant-ninja-turtles", "tetris", "tom-clancy", "tomb-raider", "turn-based-strategy", "wipeout",
    "wizardry", "worms", "wwe", "x-men", "ys",
}


class Shape(unittest.TestCase):
    def setUp(self):
        self.data = store.repo_json("exo-tags")

    def mapped(self):
        return [(kind, value, ids) for kind in ("series", "genres") for value, ids in self.data[kind].items()]

    def test_shape(self):
        self.assertEqual(set(self.data), {"note", "tags", "series", "genres"})
        self.assertIsInstance(self.data["note"], str)
        self.assertTrue(self.data["note"].strip())
        for kind, value, ids in self.mapped():
            with self.subTest(kind=kind, value=value):
                self.assertIsInstance(ids, list)
                self.assertTrue(all(isinstance(i, str) for i in ids))
                self.assertEqual(len(ids), len(set(ids)))

    def test_ids_are_slugs(self):
        ids = set(self.data["tags"]) | {i for _, _, ids in self.mapped() for i in ids}
        self.assertEqual([i for i in sorted(ids) if not SLUG.match(i)], [])

    def test_new_tags(self):
        used = {i for ids in self.data["series"].values() for i in ids}
        emojis = []
        for tag_id, tag in self.data["tags"].items():
            with self.subTest(tag=tag_id):
                self.assertLessEqual(set(tag), {"name", "emoji", "description"})
                self.assertTrue(isinstance(tag.get("name"), str) and tag["name"].strip())
                self.assertTrue(isinstance(tag.get("emoji"), str) and tag["emoji"].strip())
                self.assertIsInstance(tag.get("description", ""), str)
                self.assertIn(tag_id, used)
                emojis.append(tag["emoji"])
        self.assertEqual(len(emojis), len(set(emojis)))

    def test_no_playlist_values(self):
        self.assertEqual([v for v in self.data["series"] if v.startswith("Playlist:")], [])

    def test_known_tags(self):
        unknown = {i for _, _, ids in self.mapped() for i in ids} - set(self.data["tags"]) - KNOWN_EXISTING
        self.assertEqual(unknown, set())
        self.assertEqual(set(self.data["tags"]) & KNOWN_EXISTING, set())


if __name__ == "__main__":
    unittest.main()
