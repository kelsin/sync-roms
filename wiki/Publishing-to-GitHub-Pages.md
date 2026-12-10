`sync-roms site publish` puts a public copy of your collections page at `https://sync-roms.games/collections/<user>/` and a games page at `https://sync-roms.games/games/<user>/`, a Quests page at `https://sync-roms.games/quests/<user>/`, with a list of every user's page at `https://sync-roms.games/`, and rebuilds the pixel art page at `https://sync-roms.games/pixel/` (every picture of the spruceOS and ES-DE pixel themes, with its theme files and sizes) the Zelda art page at `https://sync-roms.games/zelda/` (every picture of the Zelda theme), a devices page at `https://sync-roms.games/devices/` (every supported device, its screens, firmwares and recommended systems) and a systems page at `https://sync-roms.games/systems/` (every system, its ROM folders, BIOS files and the devices recommending it), both built from the repo's data only. Building it needs the `SPRUCE` base theme in storage: without it nothing is published. The site is a GitHub repo served by GitHub Pages. These are the one-time steps to set it up.

The games page lists every game in storage, not only the ones in your collections: its title, system, year, tags, languages and collections, with a small and a large cover for each game, on the CDN like the collections page's (a game in both shares one copy, since keys come from the picture's content). Publishing it makes your whole library public. The first publish takes long, because every cover is read once (kept in `cache/preview-cache/` for the next ones), encoded and uploaded; later ones upload only new or changed pictures. The collections page has no storage paths, but it does list your games; a game with no scraped name or saved title shows its file name (without the extension). The Pages repo is public and its history keeps every earlier publish, so games you remove stay readable there, and each commit carries your git author name and email. The Quests page lists every quest your Quests app completed (merged from your cards and devices by [sync](Syncing-a-card) and `config apply` into `quests-history.jsonl` in the data folder, which is never uploaded to storage): a summary, the newest-first feed with each game's cover, per-game totals and per-device and per-type breakdowns. It has no ROM paths, credits ScreenScraper and uses the same CDN covers as the games page. It is published only when this computer has that history file: publishing from one without it leaves your earlier Quests page in place. Time is credited per quest, so overlapping quests each count their play. Each publish replaces only your own `collections/<user>/`, `games/<user>/` and `quests/<user>/` folders and the shared `devices/`, `systems/`, `pixel/` and `zelda/` pages; other users' folders stay as they are.

## 1. Create the repo

On GitHub, create a public repository named `sync-roms.games`. Leave it empty: no README, license or `.gitignore`.

## 2. Point sync-roms at it

`site publish` pushes to `git@github.com:kelsin/sync-roms.games.git` by default. If your repo is somewhere else:

```bash
sync-roms config set pages_repo git@github.com:<you>/sync-roms.games.git
```

Pushing uses your own git and SSH setup, so `git push` to that URL must work from this machine.

## 3. Set up the art CDN

The site's pictures are served from a Cloudflare R2 bucket rather than the Pages repo. Its settings are `cdn_bucket`, `cdn_url`, `cdn_endpoint` and `cdn_profile`.

1. In Cloudflare, create an R2 bucket named `sync-roms-art`.
2. In the bucket's **Settings → Custom Domains**, add `art.sync-roms.games`.
3. Create an R2 API token with **Object Read & Write** on that bucket. Store its access key id and secret as the AWS profile `roms-cdn` in `~/.aws/credentials` (never in `settings.json`).
4. Save the settings:

```bash
sync-roms config set cdn_bucket sync-roms-art
sync-roms config set cdn_url https://art.sync-roms.games
sync-roms config set cdn_endpoint https://<account id>.r2.cloudflarestorage.com
sync-roms config set cdn_profile roms-cdn   # the default, only needed for another profile
```

Pictures in other users' pages already in the Pages repo stay there until each user republishes: a publish moves that user's pictures (and the shared `pixel/` and `zelda/` ones) to the CDN. The CDN only grows, since a changed picture gets a new key, so clear what no page uses any more with:

```bash
sync-roms site prune-art --dry-run   # list the unused pictures, delete nothing
sync-roms site prune-art             # list them, ask Yes/No, then delete (--yes skips the question)
```

Don't run `prune-art` while anyone is publishing: a picture uploaded after the bucket was listed is safe, but one uploaded before its page is pushed looks unused (the publisher's next publish uploads missing pictures again). Everyone who publishes to one bucket must use the same `cdn_url`, because `prune-art` only counts URLs under its own `cdn_url` as referenced.

It resets the clone to the repo's `main` first and keeps every picture any page there references, other users' too, so run it after they have republished: a page still pointing at a deleted picture would show it broken. It deletes nothing, and exits 1, when `main` doesn't exist or no page on it names the CDN.

## 4. Publish once

```bash
sync-roms site publish            # your login name as the folder
sync-roms site publish --user NAME  # or another name: lowercase letters, digits, - and _
```

The CDN settings from step 3 must be set first: a publish without them stops. This creates the `main` branch, which GitHub needs before you can turn Pages on. `--dry-run` lists what would change and pushes nothing.

## 5. Turn on Pages

In the repo's **Settings → Pages**:

1. Set **Source** to **Deploy from a branch**, branch `main`, folder `/ (root)`, and save.
2. Set **Custom domain** to `sync-roms.games` and save. The `CNAME` file `site publish` writes keeps it set.

## 6. Verify the domain

In your account's **Settings → Pages** (not the repo's), add `sync-roms.games` as a verified domain. GitHub shows a `TXT` record: add it at your registrar, then click **Verify**.

## 7. DNS at the registrar

For the apex `sync-roms.games`:

| Type | Value |
|---|---|
| `A` | `185.199.108.153` |
| `A` | `185.199.109.153` |
| `A` | `185.199.110.153` |
| `A` | `185.199.111.153` |
| `AAAA` | `2606:50c0:8000::153` |
| `AAAA` | `2606:50c0:8001::153` |
| `AAAA` | `2606:50c0:8002::153` |
| `AAAA` | `2606:50c0:8003::153` |

And for `www`: a `CNAME` to `<you>.github.io`.

## 8. HTTPS

Wait for GitHub to issue the certificate (the repo's Settings → Pages says when; it can take up to a day after DNS is right), then tick **Enforce HTTPS**.

## 9. Check

- `https://sync-roms.games/` lists the users.
- `https://sync-roms.games/collections` and `/games` go back to that list.
- `https://sync-roms.games/collections/kelsin/` shows the page, with **← All users** back to the list and **All games →** to the games page.
- `https://sync-roms.games/games/kelsin/` shows every game, with links back to the list and to the collections page.
- `https://sync-roms.games/pixel/` shows the pixel art page, linked from the list; `https://sync-roms.games/pixel-art/` redirects to it.
- `https://sync-roms.games/quests/kelsin/` shows your completed quests, with the same links; the nav bar's Quests item gives a 404 for a user who never published one.
- `https://sync-roms.games/zelda/` shows the Zelda art page, linked from the list.
- `https://sync-roms.games/devices/` and `https://sync-roms.games/systems/` show the devices and systems pages, linked from the nav bar; each device links to its systems and back.

After that, run `sync-roms site publish` whenever your collections change. It commits and pushes only when something changed, then waits until the page is live: with `gh` installed and logged in it watches the repo's `pages-build-deployment` run, then fetches the page until it is the one pushed (up to 10 minutes). `--no-wait` skips the wait.
