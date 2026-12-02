# GitHub Wiki From The Repo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** User docs live in `wiki/` and a workflow publishes them to the GitHub wiki; the README shrinks to a pitch, install steps and a link to the wiki.

**Architecture:** README sections are moved (not rewritten) into one wiki page each by a one-off script, headings keep their levels so `tests/test_readme.py`'s split strings still work. The tests read all `wiki/*.md` joined, and gain link and sidebar checks. A GitHub Action rsyncs `wiki/` into `<repo>.wiki.git` on pushes to `main`.

**Tech Stack:** Markdown, Python `unittest` (via `uv run`), GitHub Actions, `rsync`.

**Spec:** `docs/superpowers/specs/2026-12-02-github-wiki-design.md`

## Global Constraints

- Always `uv run`; never bare `python`. Parse nothing from `ls` (aliased): use `find` or Python.
- Conventional Commits, imperative, lowercase; every commit ends with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Content is moved, not rewritten, apart from link fixes (spec: "Left to the builder").
- Maintainer material stays out of the wiki: Releasing, Claude Code skills, Theme art rules, `docs/pixel-sprites.md`, `docs/zelda-system-art.md`, `docs/theme-options-format.md`, `docs/superpowers/`, `docs/handheld-os-plan.html`.
- No second copy of any page; no hand edits in the wiki UI.
- Wiki page files are `wiki/<Page-Name>.md`; links between pages are `[text](Page-Name)` or `(Page-Name#anchor)`; links out of the wiki are full URLs (`https://github.com/kelsin/sync-roms/blob/main/<path>` for repo files, `https://github.com/kelsin/sync-roms#<anchor>` for the README).
- Heading levels in moved text stay as they are in the README (pages start at `##`).
- CI tests Python 3.12 to 3.15.

## Review Focus

- A moved page links to a repo file by relative path (`docs/...`, `src/...`, `tools/...`, `.claude/skills/...`): broken in the wiki. Test: every non-URL link target must be a wiki page.
- A `Page#anchor` link whose heading doesn't exist (anchor slug changed by the move). Test: anchors are checked against the target page's headings.
- A page missing from the sidebar, so unreachable. Test: sidebar lists every page.
- Content lost in the move. Check: every non-blank README line that left the README is in exactly one wiki page (Task 2).
- The README still linking to anchors that moved (`#data-folder`, `#cards-cards` ...). Check: README has no `](#` link to a heading it no longer has.
- The wiki repo not initialized: the workflow must fail with a message naming the one-time step, not succeed silently.
- A stale page left in the wiki after a rename. `rsync --delete` handles it.

---

### Task 1: Tests read `wiki/` and check links

**Files:**
- Rename: `tests/test_readme.py` → `tests/test_wiki.py` (`git mv`)
- Modify: `tests/test_wiki.py`; any file naming `test_readme` (check `tools/run_tests.py`, `CLAUDE.md`, `.github/workflows/test.yml` with `grep -rn test_readme`)

**Interfaces:**
- Produces: `wiki_text() -> str` (all `wiki/*.md` sorted by name, joined with `"\n\n"`), `WIKI` (path of `wiki/`), `slugs(page_text: str) -> set[str]` (GitHub heading anchors: lowercase, backticks and characters other than word characters, spaces and hyphens removed, spaces to `-`).

- [ ] **Step 1: Rename and repoint.** `git mv tests/test_readme.py tests/test_wiki.py`; replace `README`/`readme()` with `wiki_text()` (keep the `readme_flags` logic and the split strings unchanged; the layouts test reads `wiki_text()` too); change failure messages from "README" to "wiki". Fix any reference to the old module name found by the grep.
- [ ] **Step 2: Add `class WikiLinks(unittest.TestCase)`** with:
  - `test_every_link_resolves`: for each `wiki/*.md`, every markdown link target not starting with `http://`, `https://` or `mailto:` is `Page` or `Page#anchor` or `#anchor` (this page); `wiki/<Page>.md` exists and `anchor in slugs(<that page>)`. Failure message names the page and target.
  - `test_sidebar_lists_every_page`: `wiki/Home.md` and `wiki/_Sidebar.md` exist; every other page name appears as a link target in `_Sidebar.md`.
- [ ] **Step 3: Run** `uv run python -m unittest tests.test_wiki -v` (stdin closed). Expected: FAIL/ERROR (no `wiki/` yet).
- [ ] **Step 4: Commit** `test: read the user docs from wiki/ and check its links`.

### Task 2: Move the README into wiki pages

**Files:**
- Create: `wiki/Getting-started.md`, `Syncing-a-card.md`, `Commands.md`, `Cards.md`, `Editing-games.md`, `Layouts.md`, `Saves.md`, `Uploading-ROMs.md`, `Scraping.md`, `Storage-and-SD-cards.md`, `How-it-works.md`, `Troubleshooting.md`
- Modify: `README.md`
- One-off script (not committed): `/private/tmp/claude-501/-Users-kelsin-src-sync-roms--claude-worktrees-dark-mode-android-config-62bfc4/00a77b71-9d41-486e-ad73-97c8c8a9d154/scratchpad/split_readme.py`, run with `uv run python -I`.

**Interfaces:**
- Consumes: Task 1's `tests/test_wiki.py`.
- Produces: the page set above; README keeping only its title and intro paragraph, `## Install` through `### AWS profiles`, `## Claude Code skills`, `## Releasing (maintainers)`.

Heading → page mapping (a section runs to the next `##`, headings keep their level):

| README section(s) | Page |
|---|---|
| intro bullets (storage first run) and the setup-guide paragraph, under a new `## First run` | Getting-started |
| Syncing a card, What a sync does, Scraped data on the card, Vita games, Unattended use, List keys | Syncing-a-card |
| Commands, Options, Settings (`config`), Data folder | Commands |
| Cards (`cards`), `cards.json`, Guest cards | Cards |
| Editing a card's games, Editing from scripts, Tags, Collections, Surprise | Editing-games |
| What each layout gets (all `###` layouts), GPU drivers | Layouts |
| Moving saves between cards | Saves |
| Uploading ROMs, Fixing playlists, Preparing disc images, PICO-8 carts | Uploading-ROMs |
| Scraping from ScreenScraper, Cleaning scraped data | Scraping |
| Cleaning macOS files, Storage cache, Flashing an SD card, Formatting an SD card | Storage-and-SD-cards |
| How it works | How-it-works |
| Troubleshooting, Transfer speed | Troubleshooting |

- [ ] **Step 1: Write the script** to slice `README.md` by heading per the table (match headings by text, not line numbers), write the pages, and print a report. It also rewrites links: `](#slug)` to a moved heading becomes `](Page#slug)` (or `](#slug)` on the same page); to a heading that stays in the README becomes `](https://github.com/kelsin/sync-roms#slug)`; relative repo paths (`docs/`, `src/`, `tools/`, `.claude/`) become `https://github.com/kelsin/sync-roms/blob/main/<path>`. In the README, `](#slug)` links to moved headings become `https://github.com/kelsin/sync-roms/wiki/<Page>#slug`.
- [ ] **Step 2: Add to the README** (after the intro paragraph) a `## Documentation` section: one sentence and a link to `https://github.com/kelsin/sync-roms/wiki`, plus a list of the main pages.
- [ ] **Step 3: Verify nothing was lost.** In the script or a one-liner: the multiset of non-blank lines of the original README equals that of (new README + all wiki pages) minus the lines the script changed (links) and added (`## First run`, `## Documentation`); print any difference and inspect it.
- [ ] **Step 4: Run** `uv run python -m unittest tests.test_wiki -v`. Expected: the Options, Commands, layouts and Settings tests PASS; `test_every_link_resolves` PASS; `test_sidebar_lists_every_page` still FAILS (Task 3).
- [ ] **Step 5: Commit** `docs: move the user docs from the readme to wiki/`.

### Task 3: Home, sidebar and the docs that belong in the wiki

**Files:**
- Create: `wiki/Home.md`, `wiki/_Sidebar.md`
- Move (`git mv`): `docs/emulator-saves.md` → `wiki/Emulator-saves.md`; `docs/github-pages.md` → `wiki/Publishing-to-GitHub-Pages.md`
- Modify: every file that names the moved paths (find with `grep -rn "emulator-saves\|github-pages" . --exclude-dir=.venv --exclude-dir=.git`: `CLAUDE.md`, `src/`, `tests/`, `tools/`, the new pages), `CLAUDE.md` (see Step 3)

**Interfaces:**
- Consumes: the page names from Task 2.
- Produces: `Home.md` (what sync-roms is in two sentences, then "I want to…" links grouped by task to every page, with an install link to the README); `_Sidebar.md` listing every page as `[Title](Page-Name)`.

- [ ] **Step 1: Write `Home.md` and `_Sidebar.md`**; the sidebar lists all 14 content pages (the 12 from Task 2 plus Emulator-saves and Publishing-to-GitHub-Pages).
- [ ] **Step 2: Move the two docs and fix references.** Inside the moved pages fix relative links by the same rules as Task 2; elsewhere point to `wiki/Emulator-saves.md` and `wiki/Publishing-to-GitHub-Pages.md`. Link to them from `Saves.md` and `Editing-games.md` (the Collections / GitHub Pages section) where the README text mentioned those docs.
- [ ] **Step 3: Update `CLAUDE.md`:** the CLI bullet naming `tests/test_readme.py` and "the README's Options table …" now names `tests/test_wiki.py` and the wiki's pages; the storage-table and card-field mentions of `docs/emulator-saves.md` / `docs/github-pages.md` follow Step 2; add one bullet under "Commits and releases" or a new "User docs" heading: user docs live in `wiki/`, published to the GitHub wiki by `.github/workflows/wiki.yml`; never edit the wiki directly; links out of the wiki are full URLs.
- [ ] **Step 4: Run the full suite:** `uv run python tools/run_tests.py` (stdin closed). Expected: all PASS, including both `WikiLinks` tests.
- [ ] **Step 5: Commit** `docs: add the wiki home page and sidebar, move the saves and pages guides in`.

### Task 4: Publish workflow

**Files:**
- Create: `.github/workflows/wiki.yml`

**Interfaces:**
- Consumes: `wiki/` from Tasks 2-3.

- [ ] **Step 1: Write the workflow** `wiki`: triggers `push` to `main` with `paths: ['wiki/**', '.github/workflows/wiki.yml']` and `workflow_dispatch`; `permissions: contents: write`; `concurrency: wiki` (no cancel); one job on `ubuntu-latest`: checkout; `git clone "https://x-access-token:${{ github.token }}@github.com/${{ github.repository }}.wiki.git" /tmp/wiki` and, when the clone fails, `echo "::error::The wiki repo doesn't exist yet: save any page once in the wiki UI (Wiki tab → Create the first page), then re-run this workflow"` and `exit 1`; `rsync -a --delete --exclude .git wiki/ /tmp/wiki/`; in `/tmp/wiki` set `user.name github-actions[bot]`, `user.email 41898282+github-actions[bot]@users.noreply.github.com`, `git add -A`, and when `git diff --cached --quiet` is false commit `docs: publish wiki from <short sha>` and `git push`.
- [ ] **Step 2: Validate the YAML** parses: `ruby -ryaml -e 'YAML.load_file(".github/workflows/wiki.yml")'`. Expected: no error. Dry-run the sync locally: `rsync -a --delete --exclude .git --dry-run wiki/ "$(mktemp -d)"/` lists every page and no non-`.md` file.
- [ ] **Step 3: Commit** `ci: publish wiki/ to the github wiki`.
- [ ] **Step 4 (user, after merge):** save one page in the wiki UI so the wiki repo exists, then run the `wiki` workflow once with "Run workflow" and open the wiki to check it.
