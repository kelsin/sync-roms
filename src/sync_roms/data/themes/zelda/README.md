# Zelda theme art

- `cards/<id>-f.png` and `cards/<id>-n.png` (`sidon`, `riju`, `mineru`, `rauru`): focused and normal main menu cards, 156x328.
- `bg-title-james.png` and `bg-title-kelsin.png`: the Triforce and "James" (the `James` variants) or "Kelsin" (`Kelsin`, the default) in the ToTK theme's own font, 196x51.
- `collections/Imgs|Imgs_med|Imgs_small/<id>.png`: Zelda-style collection art for spruce cards, always put in `Collections/Zelda/` (336x480, 210x300, 140x200), from the outline drawings of `tools/gen_theme_art.py`. Regenerate with `uv run python tools/gen_zelda_art.py` (reads HYLIA from the ToTK theme; `--sheet` writes a contact sheet to the cache).
- `systems/Imgs|Imgs_med|Imgs_small/<outline id>.png`: the same cards for the systems spruce cards sync, named by their Art Book Next outline id (ES-DE ids), plus `_default`. All 212 outline systems are drawn in `tools/zelda_systems/`, each redrawn whole from its outline and photos of the real thing. Regenerate the spruce set with `uv run python tools/gen_zelda_systems.py`. To make every system's card (for another frontend later), add `--all`, or name the ids. `--sheet` writes a contact sheet to the cache, and `--ref` the outlines next to their cards. How to draw a new one: `docs/zelda-system-art.md`.
- `icons/<id>.png` and `icons/sel/<id>.png`: the system icons (normal and selected, 132x143, one per icon of the ToTK theme's `icons/` and `icons/sel/`): a Zonai-swirl card with a cream (selected: gold) frame, the system as a hand-drawn gold line drawing, a divider with a Triforce and the name in HYLIA. Regenerate with `uv run python tools/gen_zelda_icons.py` (reads HYLIA and the icon names from the ToTK theme; `--sheet` writes contact sheets to the cache).

Regenerate with `uv run python tools/gen_zelda_theme.py` (reads the ToTK theme from storage, downloads the renders into the cache, writes a review sheet there).

## Credits

- Character art (c) Nintendo, from Zelda Wiki:
  - https://cdn.wikimg.net/en/zeldawiki/images/5/54/TotK_Sidon_Artwork_2.png
  - https://cdn.wikimg.net/en/zeldawiki/images/1/14/TotK_Riju_Artwork_2.png
  - https://cdn.wikimg.net/en/zeldawiki/images/1/10/TotK_Mineru_Artwork.png
  - https://cdn.wikimg.net/en/zeldawiki/images/a/a4/TotK_Rauru_Artwork_2.png
- Card frame, swirl background, Triforce and the HYLIA font: the ToTK PyUI theme, adapted by CraigN (CruxisMithos) from NaraMakesGames' Onion theme; HYLIA font by Ruidacosta.
