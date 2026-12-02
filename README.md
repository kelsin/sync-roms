# 🎮 sync-roms

Interactive script that downloads ROMs and the BIOS files they need from your storage (an S3 bucket or a folder) into local folders. Files you already have (same size) are skipped, so re-running it only fetches what's new or missing.

The first run asks where storage is and saves the answer in `settings.json` in the [data folder](https://github.com/kelsin/sync-roms/wiki/Commands#data-folder):

- **A bucket name** is saved as `bucket`. It then asks for an optional custom S3 endpoint URL (blank for AWS), saved as `endpoint`, for S3-compatible storage such as MinIO or Cloudflare R2 (requests then use path-style addressing).
- **An absolute folder path** (a mounted network share, `/Volumes/roms`, or `~/roms`) is saved as `root` and replaces the bucket and AWS entirely, with the same layout (`<system>/…`, `BIOS/…`, `scrapes/…`). An answer with a `/` (other than `s3://…`) or naming an existing folder is a folder, never a bucket name.
- **With no terminal to ask on**, set `ROMS_BUCKET` or `ROMS_ROOT` (or pass `--bucket` or `--root`).

## Documentation

The full documentation lives in the [sync-roms wiki](https://github.com/kelsin/sync-roms/wiki). Main pages:

- [Getting started](https://github.com/kelsin/sync-roms/wiki/Getting-started): first run and setup
- [Syncing a card](https://github.com/kelsin/sync-roms/wiki/Syncing-a-card): what a sync does, unattended use
- [Commands](https://github.com/kelsin/sync-roms/wiki/Commands): every command, option and setting
- [Cards](https://github.com/kelsin/sync-roms/wiki/Cards) and [Editing games](https://github.com/kelsin/sync-roms/wiki/Editing-games): cards, picks, tags, collections
- [Layouts](https://github.com/kelsin/sync-roms/wiki/Layouts): what each firmware gets
- [Saves](https://github.com/kelsin/sync-roms/wiki/Saves), [Uploading ROMs](https://github.com/kelsin/sync-roms/wiki/Uploading-ROMs), [Scraping](https://github.com/kelsin/sync-roms/wiki/Scraping), [Storage and SD cards](https://github.com/kelsin/sync-roms/wiki/Storage-and-SD-cards)
- [How it works](https://github.com/kelsin/sync-roms/wiki/How-it-works) and [Troubleshooting](https://github.com/kelsin/sync-roms/wiki/Troubleshooting)

## Install

With Homebrew (macOS and Linux):

```bash
brew tap kelsin/tap
brew trust kelsin/tap
brew install sync-roms
```

Recent Homebrew versions refuse to load formulae from a tap you haven't trusted (`Refusing to load formula ... from untrusted tap`), so `brew trust` is needed once per machine. Trusting is your call: it lets Homebrew run this tap's formulae, so read [the formula](https://github.com/kelsin/homebrew-tap/blob/main/Formula/sync-roms.rb) first if you like.

Or with pipx:

```bash
pipx install git+https://github.com/kelsin/sync-roms
```

Then run `sync-roms --help`.

### Upgrade

```bash
brew update && brew upgrade sync-roms     # Homebrew
pipx upgrade sync-roms                    # pipx
```

Your settings and cards in the data folder are never touched by an install or upgrade.

## Requirements

- **python3** (3.12+); boto3, textual and textual-image (which brings Pillow) are installed with the package
- An AWS profile named **`roms-readonly`** with read access to storage (not needed with a storage folder; set `ROMS_PROFILE` to use a different profile name), defined in `~/.aws/config` and `~/.aws/credentials`
- Only for `prepare` (and `cards install`, which needs just the 7z): **7z** and **chdman**, and optionally **unar** (used for `.rar` when installed; `sync-roms install` installs all three with Homebrew), plus **extract-xiso** for Xbox (no Homebrew formula: build it from [XboxDev/extract-xiso](https://github.com/XboxDev/extract-xiso) with `cmake -B build && cmake --build build`) and **iso2zar** for Xbox 360 (no formula: build it from [iso2zar](https://codeberg.org/NeverAnswers/iso2zar) with `cargo build --release`)

### AWS profiles

Create the read-only profile (used for everything that only reads) and, if you write to storage (`upload`, `scrape`, `tags edit` and the like), the write profile. Each asks for an access key, secret, and region (`us-east-1`):

```bash
aws configure --profile roms-readonly
aws configure --profile roms
```

## Claude Code skills

The repo ships [Claude Code](https://claude.com/claude-code) skills in `.claude/skills/` for upkeep that needs judgment. Run one from the repo root with `/<name>`, or just describe the task. The storage skills show what they would change and write nothing until you approve.

| Skill | Use it to |
|---|---|
| `dedup-names` | Find ROMs of one system shown under the same scraped name (fan translations, regional releases, mis-scrapes) and give each a qualifier, or re-scrape the ones matched to the wrong game. Only edits `scrapes/<system>/metadata.json`. |
| `match-translations` | Match the fan-translated (`[T-En]`) ROMs waiting in `sync-roms scrape review` to ScreenScraper games under their original Japanese titles, titled `<name> - Translated`. |
| `refresh-drivers` | Re-research the suggested Adreno GPU (turnip) drivers in `drivers.json` and the devices' `gpu` ids, and open a PR if anything changed. |
| `update-variants` | After new uploads, find ROMs that are variants of tagged games (remasters, enhanced ports, translations) and add them to the games' `variants`; also flags variants no longer in storage. Remembers judged ROMs in storage's `variants-checked.json`. |

## Releasing (maintainers)

Commits and PR titles on `main` use [Conventional Commits](https://www.conventionalcommits.org) and PRs are squash-merged, so the PR title becomes the commit. release-please keeps a release PR open; merging it tags `vX.Y.Z` and attaches the sdist. To publish that version to Homebrew, in a checkout of [kelsin/homebrew-tap](https://github.com/kelsin/homebrew-tap):

```bash
brew bump-formula-pr --version X.Y.Z --url https://github.com/kelsin/sync-roms/releases/download/vX.Y.Z/sync_roms-X.Y.Z.tar.gz kelsin/tap/sync-roms
```

If the Python dependencies changed, run `brew update-python-resources kelsin/tap/sync-roms` first, then `brew test` and `brew audit --strict kelsin/tap/sync-roms`.
