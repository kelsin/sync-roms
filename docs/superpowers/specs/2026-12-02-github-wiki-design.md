# GitHub wiki from the repo

## Intent

Users who just want to sync a card shouldn't have to read a 750-line README or dig through `docs/` in the repo. The GitHub wiki becomes the friendly front door, and it is generated from files in the repo so it never drifts or gets edited by hand.

## Goals

- User docs live in `wiki/` as one page per topic, written for users.
- A workflow publishes `wiki/` to the wiki repo on every push to `main`.
- The README shrinks to a short pitch, install steps and a link to the wiki.
- `docs/*.md` pages users need move into `wiki/`.

## Non-goals / anti-goals

- No hand edits in the wiki UI (the next publish overwrites them).
- Maintainer material stays out of the wiki: Releasing, Theme art, Zelda art, Pixel sprites, Claude Code skills, `docs/superpowers/`, `docs/handheld-os-plan.html`.
- No second copy of any page: each page lives in exactly one place.

## Approaches

- **A. Generate pages from README + `docs/`.** Keeps one big README; wiki friendlier, repo front page unchanged. Rejected: doesn't fix the README.
- **B. Move user docs into `wiki/` (chosen).** README shrinks; tests and CLAUDE.md follow the move.

## Design

- `wiki/Home.md` (what it is, where to start), `wiki/_Sidebar.md` (page list), then pages split from the README sections: Install, Syncing a card, Commands and Options, Settings, Cards, Editing games / Tags / Collections, Layouts (what each layout gets), Saves, Uploading ROMs, Scraping, Storage tools (cache, clean, prepare, playlist), Flashing and formatting, Troubleshooting. `docs/emulator-saves.md` and `docs/theme-options-format.md` or `github-pages.md` move in only if user-facing (builder decides per file, noting the call).
- File names are wiki page names (`Syncing-a-card.md`); links between pages use wiki links, not README anchors.
- `.github/workflows/wiki.yml`: on push to `main` touching `wiki/**`, check out the repo and the wiki repo (`<repo>.wiki`, default `GITHUB_TOKEN`, `contents: write`), `rsync --delete` `wiki/` into it, commit and push if changed.
- One-time manual step: save any page in the wiki UI so the wiki repo exists.
- `tests/test_readme.py` reads the Options, Commands, layouts and Settings content from the `wiki/` pages; its checks are unchanged. CLAUDE.md's "CLI" and "Setup guide" mentions of the README point at `wiki/`.
- README keeps: title, one-paragraph description, Install, Requirements, link to the wiki, Releasing for maintainers.

## Left to the builder

Exact page boundaries and names, which `docs/*.md` are user-facing, and wording of Home. Content is moved, not rewritten, apart from link fixes.
