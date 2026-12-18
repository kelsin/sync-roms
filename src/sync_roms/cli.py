"""Download ROMs and BIOS files from your ROM storage."""
import ast
import os
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from . import __version__, android, android_releases, azahar, bezels, budget, cardedit, cardfs, clean, commands, downloads, drivers, esde_pixel, esde_zelda, frontend, install, inventory, kids, m3u, names, overlays, picker, psp_addons, runtime, s3, scrape_plan, store, tags
from . import dosbox_conf, knulli_conf, muos_collections, nextui_folders, onion_surprise, pico8, portmaster, quests_history, raofflineproxy, rocknix_collections, saves, scummvm_compat, scummvm_games, scummvm_unpack, spruce_collections, spruce_bootlogo, spruce_emu, spruce_os, spruce_fixes, spruce_hotkeys, spruce_quests, spruce_retroarch, spruce_screensaver, spruce_settings, spruce_splore, spruce_syncthing, spruce_themes, spruce_wifi, splore, surprise, theme_options, themeart, ui, usersettings, vita
from . import collections as colls
from . import guest as guests


ALIASES = {"card": "cards", "game": "games", "tag": "tags", "collection": "collections", "theme": "themes", "save": "saves",  # alias -> main name
           "device": "devices", "layout": "layouts", "playlists": "playlist", "scrapes": "scrape", "downloads": "download", "port": "ports",
           "umount": "unmount", "st": "syncthing"}


def canonical(word):
    """A command's main name: the word itself unless it's an alias."""
    return ALIASES.get(word, word)

SUBCOMMANDS = {  # name -> (usage, one-line summary)
    "sync": ("[CARD]", "download the ROMs, BIOS and scraped data for a card (this is what plain `sync-roms CARD` does)"),
    "resync": ("[CARD]", "sync a card like `sync` but keep all its surprises and game picks as they are: no surprise picker, no card editor"),
    "edit": ("", "interactive editor: cards, tags, collections, device systems"),
    "games": ("list|add|remove|full|export|import", "edit a card's games, interactively or from scripts"),
    "tags": ("edit|suggest", "edit the tags in storage by hand (games, names, emoji, merging, deleting), or add tags from scraped genres"),
    "collections": ("edit|import|retitle", "edit your collections of favourite games (saved in ~/.sync-roms/collections/), import ones exported from a share page, or set their titles to the scraped names"),
    "site": ("page|publish|prune-art|share|unshare|update", "write a shareable HTML page of your collections and games, publish it to sync-roms.games, delete the CDN pictures no page uses, share the page on your tailnet, or share and publish it in one go"),
    "themes": ("update|pick|build|publish|palettes", "copy the latest Art Book Next for ES-DE and the PyUI themes for spruce from GitHub into storage; build and publish custom spruce themes"),
    "download": ("pico8", "add the PICO-8 BBS Featured carts storage doesn't have, and newer revisions of those it has"),
    "ports": ("search|download|done|needed", "put PortMaster ports and the runtimes they need in storage, from PortMaster's catalogue"),
    "exo": ("import|gaps [TORRENT]|tags [TORRENT ...]|update", "bring storage in line with a stored eXo torrent: download what storage lacks, put the games in dos/, scummvm/, windows3x/, windows9x/ or apple2gs/ (DOSBox Pure configs, ScummVM ids) and the other files in os/exo/, delete what the torrent dropped; list what storage lacks; suggest tags and collection picks from the packs' metadata"),
    "play": ("[check|reset] [SYSTEM] [GAME]", "pick a DOS, Windows 3.x, ScummVM, Apple IIGS, interactive fiction or DREAMM game from storage, unpack it into a local library and run it in an emulator on this computer"),
    "flash": ("", "write a Knulli, BaseOS, muOS, ROCKNIX or OakMoss image from storage's os/ to an SD card"),
    "format": ("", "erase an SD card as exFAT or FAT32 with a picked label"),
    "unmount": ("", "tidy an SD card, then unmount it (macOS) or eject it (Windows)"),
    "mount": ("", "mount again an SD card that was unmounted but not pulled out (macOS)"),
    "cards": ("[list|new|set|rename|layout|install|clean|delete|copy|export|import]", "list and manage the cards you've synced"),
    "saves": ("stash|apply [CARD] [--retroarch DIR], manage, serials", "copy saves and states of RetroArch and standalone emulators to and from storage"),
    "devices": ("[ID]", "list the supported devices, or one device's systems"),
    "layouts": ("[ID]", "list the firmware card layouts, or one layout's folders and devices"),
    "upload": ("[DIR]", "upload ROMs to the storage folder of a system you pick"),
    "diff": ("[DIR]", "list the ROMs in only DIR or only storage, ignoring renames"),
    "scrape": ("[SYSTEM | match SYSTEM ROM GAME | review [SYSTEM] | missing [SYSTEM] | art [SYSTEM] | clean]", "scrape the ROMs that have no metadata from ScreenScraper into storage's scrapes/ folder"),
    "refresh": ("[--full]", "after changing storage: update the cache, scrape every missing ROM, retitle your collections, make the box art, share and publish your collections"),
    "playlist": ("[DIR]", "create or fix the .m3u playlist of every multi-disc game"),
    "prepare": ("[DIR]", "unzip archives and convert disc images to verified .chd"),
    "install": ("", "brew install the 7z, unar, chdman and aria2c that `prepare` and big downloads use"),
    "cache": ("[update [--full]]", "show the storage cache every command reads file lists and sizes from, or update it"),
    "storage": ("clean", "delete macOS's ._ and .DS_Store files from storage"),
    "config": ("show|path|set NAME VALUE|unset NAME|import [CARD]|apply [CARD]|push USER@HOST|syncthing-login|ca|cert CARD|certs|1password", "show the effective settings and where each comes from, or change one"),
    "guide": ("", "open the device setup guide (steps to finish a device by hand) in a browser"),
    "syncthing": ("[CARD]", "open a device's Syncthing web UI (https://<host>.local:8384) in a browser"),
    "doctor": ("", "check the AWS profile, storage access, tools and your data files"),
    "check": ("", "validate cards.json, surprises.json, the device overlay, tags.json and your collections"),
    "estimate": ("[-l LAYOUT]", "pick systems and see how much space their ROMs, scrapes and BIOS take: everything in storage, or what a layout syncs (read-only)"),
    "completion": ("bash|zsh|fish", "print a shell completion script"),
}

TOPICS = {
    "sync": """
  sync-roms [sync] [CARD] [--dry-run] [--ask] [--yes] [-d, --device ID|full] [-l, --layout NAME]
      [--no-delete] [--no-clean] [--no-eject]

  CARD is the card or folder root (default: the current directory); the chosen firmware decides the
  folders inside it (ES-DE ROMs/ BIOS/, Knulli roms/ bios/, Onion Roms/ BIOS/). Missing folders are
  created after you confirm.

  FLOW
   1. Pick a device (its recommended systems come from device-systems.json plus your overlay) or
      Full, then its firmware. Remembered per card folder name and used without asking next time;
      --ask confirms it first. --device/--layout set it without the picker (and save it).
   2. Interactively, you pick which of the card's surprises to keep, then the card editor opens,
      showing the card's size and how much isn't on it yet as you add games and collections;
      otherwise every surprise is replaced. Then, with Surprise on, the empty slots are filled.
   3. Every system with games picked on the card is synced. The totals to download are shown: ROMs,
      BIOS, scraped data and, where the card gets them, Android APKs, bezels, GPU drivers, 3DS
      installs and SD data and Onion themes.
   4. Card files spelled differently from storage are renamed, and unwanted ones that match a
      missing file are moved to its place. Local ROMs no longer in a system's list, in a system with
      no games listed, or in a system the card's device no longer lists, and old RetroArch overlays,
      are listed and, after you confirm (default no), deleted first so the free space shown is
      accurate. Then free space is shown and you confirm the download.
   5. ROMs download, then BIOS: BIOS for every system with ROMs on the card is installed, games
      picked or not. Then what the card's layout gets: Android APKs, bezels, GPU drivers (old ones
      are removed), 3DS updates and DLC (old ones are removed) and SD data, PICO-8, the Onion
      Surprise app, RAOfflineProxy and Onion themes.
   6. Scraped data for the card's games is installed from storage's scrapes/ folder, then media on
      the card for ROMs it doesn't have is removed, in every system's folder, synced or not.
   7. Onion, Allium and Spruce system folders left with no ROMs and nothing else are removed, synced
      or not. The card's collections and their art are written, a Spruce card gets the newest
      spruceOS 7z, and last the card is ejected.

  --dry-run   show what would be downloaded and deleted, change nothing
  --yes       answer every prompt with its default (a default-no prompt, like deleting files, stays
              no)
  --no-delete never delete anything from the card: ROMs no longer in the lists, their media, old
              drivers, retired collections and their art, and empty system folders are listed as
              kept and the delete prompt is skipped (for adding games to a card someone set up by
              hand)
  --guest     make CARD a guest card (saved; F in the card editor turns it off): its picks are
              seeded from the storage ROMs on it, only ROMs, BIOS and scrapes are copied, no file on
              it is overwritten, and only the seeded ROMs you deselect are deleted, with their media
  --no-clean  skip the end-of-run card tidy (.metadata_never_index, .fseventsd, ._ files)
  --no-eject  leave the card mounted (by default a Mac unmounts, and Windows ejects, all of the
              card's volumes after a run with no failures; "eject": false in settings.json turns
              that off for every run)

  A run that wrote to the card (not --dry-run) creates .metadata_never_index in CARD, empties its
  .fseventsd, and on a Mac deletes its ._ files. On a Mac, a run (not --dry-run or --no-clean) first
  offers sudo mdutil to turn Spotlight off when it is indexing the card (sudo asks for your
  password), before anything is written to it.
""",
    "games": """
  sync-roms games list -c, --card NAME [-j, --json]
  sync-roms games add SYSTEM KEY... -c, --card NAME [-n]
      KEY: file name, SYSTEM/file key, or a glob like 'Mario*'
  sync-roms games remove SYSTEM KEY... -c, --card NAME [-n]
  sync-roms games full SYSTEM on|off -c, --card NAME [-n]
  sync-roms games export -c, --card NAME      one SYSTEM/file per line (full systems as 'SYSTEM/*'),
                                            then '@collections ID', '@frontend_collections NAME',
                                            '@drivers NAME', '@pico8 ZIP', '@surprise true|false'
                                            (only when it differs from the layout's default: on for
                                            esde/knulli/rocknix/emudeck/muos/nextui/onion/spruce,
                                            off for allium) and '@surprises SYSTEM/file' lines
  sync-roms games import FILE -c, --card NAME [-n]
      add the games in such a file (- reads it from standard input); '@' lines replace the card's
      collections / frontend_collections / drivers / surprises and set pico8, and set Surprise on or
      off

  --card NAME is required: a card's games are saved in ~/.sync-roms/cards.json with the previous
  version kept as .bak. Removing only drops a game from the list. In the editor: / filters, Space
  toggles a row, a all/none shown, u reverts the list, o cycles all/on/changed, f toggles a full
  system, S opens the settings menu (Surprise, theme, collections, RetroAchievements,
  RAOfflineProxy, Kids Mode, Syncthing); in a games
  list, s narrows it by tags (Enter cycles a tag: needed, left out, off), N switches between
  scraped names and file names and E shows or hides file extensions. ? in any list shows all
  its keys.
""",
    "tags": """
  sync-roms tags edit                         edit the tags in storage (games, names, emoji,
                                              new, merged and deleted tags)
  sync-roms tags suggest [SYSTEM ...]         tags for games from their scraped ScreenScraper genre,
                                              to review (all systems by default)

  The tags are shared by everyone using this storage: they are storage's tags.json. Every change is
  saved as you make it; nothing else in storage or ~/.sync-roms changes. Pick a tag to list its
  games: Space switches one off, / finds a game, A adds games (after a search, from all systems
  with it) and S opens its settings: rename it, change its emoji or description, add the games of
  another tag, merge it into another tag or delete it. n in the list adds a tag. Q in a tag leaves
  the editor, with what you toggled saved.

  suggest covers every version of each game (the tagged games, and the full English games of storage
  that aren't one of their files) and lists each tag the game's genre maps
  to (src/sync_roms/data/genre-tags.json) and it lacks, all checked. Enter adds the checked ones;
  the unchecked ones are remembered in tags.json and not suggested again.
""",
    "collections": """
  sync-roms collections edit                  edit your collections of favourite games
  sync-roms collections import FILE... [--dry-run] [--yes]
                                              add collections exported from a site page
  sync-roms collections retitle [--dry-run]   set each game's title to its scraped name

  Your own lists of games, saved to ~/.sync-roms/collections/<id>.json
  after Done or Esc shows the changes; Quit discards. No git or gh needed, and nothing goes to
  storage or the repo. Deleting a collection that cards use asks first,
  then removes it from them (the file is kept as <id>.json.bak). In a card's system list, l adds a
  collection to that card. Theme art picks the picture (Action, RPG, ...) the collection gets on
  ES-DE, Knulli and ROCKNIX cards that use Art Book Next.

  collections import adds such files to your collections, under the id of the collection's name
  (never the file name). When that id is taken it lists the games only in the file and only in
  yours, then asks: merge (the default, and what --yes does: your collection gets the file's games
  it lacks, keeping your name, description, art and notes), replace (the old file is kept as
  <id>.json.bak), rename (asks for a new name) or skip. Without a terminal and without --yes a
  taken id is skipped. --dry-run says what each file would do and writes nothing. Exits 2 when no
  file could be read.

  collections retitle rewrites the title saved with each game to its scraped name (else its file
  name) and only touches collections where one changed; --dry-run lists the changes and writes
  nothing. `refresh` runs it. The page already shows scraped names first.
""",
    "site": """
  sync-roms site page [-o, --out FILE]            write an HTML page of your collections and open it
  sync-roms site prune-art [--dry-run] [--yes]
                                              delete CDN pictures no published page uses
  sync-roms site publish [-u, --user NAME] [-W, --no-wait] [--dry-run]
                                              publish that page to https://sync-roms.games/
  sync-roms site share                        share that page on your tailnet with tailscale serve
  sync-roms site unshare                      stop serving it
  sync-roms site update [-u, --user NAME]         run site share, then site publish

  The pages show your collections (from `sync-roms collections edit`) and every game in storage.

  site page writes one self-contained HTML page (your games, tags and collection pictures, no
  network needed) to ~/.sync-roms/share/collections/index.html, or to FILE, and opens it. It holds
  your game lists and storage paths, so share it only if you're fine with that. Its Export button
  downloads a collection as <id>.json.

  site share builds the page when it isn't there yet, runs a small local server for only its
  folder, and has tailscale serve forward https://<machine>.<tailnet>.ts.net/roms/ to it
  (Serve and HTTPS must be on for your tailnet), then prints and copies the link. Run site
  page to refresh the served page. The server stops with unshare, which also turns off just that
  path, or a restart: run share again after a restart.

  site publish puts a public copy of the page (no storage paths, but your game lists; a
  game with no scraped name or saved title shows its file name) in a clone of the Pages repo
  (the pages_repo setting, default git@github.com:kelsin/sync-roms.games.git; kept in
  ~/.sync-roms/cache/pages/), in collections/<user>/ and games/<user>/ (your login name, or
  --user NAME: lowercase letters, digits, - and _), with the site's list of users at its root
  and the pixel art page (every picture of the pixel themes) in pixel/ and the Zelda art page
  in zelda/, then commits and pushes when anything changed, then waits until GitHub Pages has
  the page live
  (watching the deploy run with gh when it is installed and logged in; --no-wait doesn't wait).
  Only your own folders, pixel/ and zelda/ are replaced. When storage can't be reached, or
  has no SPRUCE base theme, it publishes nothing.
  --dry-run lists what would change and pushes nothing.
  Setting up the repo and domain:
  https://github.com/kelsin/sync-roms/wiki/Publishing-to-GitHub-Pages

  site prune-art resets the Pages repo clone to its main, finds the pictures on the CDN
  that no page there references (other users' pages count), lists them (a count and the first
  few keys) and, after a Yes/No question with no default, deletes them. --yes skips the
  question; without a terminal and without --yes it deletes nothing; --dry-run only lists them.
  It deletes nothing when the repo has no main branch or no page there names the CDN. Needs the
  cdn_* settings.

  site update runs site share, then site publish (with --user NAME when
  given), stopping at the first that fails. It has no --dry-run: run site publish --dry-run.
""",
    "themes": """
  sync-roms themes update [--dry-run]         put the latest Art Book Next for ES-DE and the PyUI
                                              themes in storage

  Downloads the GitHub archive of the theme's latest commit (about 200 MB) and replaces
  os/esde/themes/ in storage (write profile). Syncs copy it from there onto ES-DE cards that use Art
  Book Next, so the Surprise collection has its art; a card's copy is replaced when storage has a
  newer commit. Does nothing when storage already has the latest. It also refreshes the PyUI themes
  for spruce in os/spruceos/themes/ (the spruceUI/PyUI-Themes release, unpacked with 7z; folders you
  add there yourself are left alone).

  sync-roms themes pick                       choose the PyUI themes every spruce card gets by
                                              default (saved as spruce_themes)

  sync-roms themes build [STYLE...] [-o, --out DIR]
      build custom spruce themes

  Builds each named custom theme style (Pixel, Zelda; both without names). Each is built once, under
  its own name, with its variants (Pixel: Consoles or Controllers in every one of the 42 palettes,
  Gruvbox, Arcade, Candy, ..., Monochrome) as data in options/. The theme goes into the cache's
  themes/build/ folder, or into DIR/<theme> with --out (replaced); the folders are printed. The base
  theme is read from storage, so run `sync-roms themes update` first (Pixel from
  os/spruceos/themes/SPRUCE/, Zelda from os/spruceos/themes/ToTK/). Nothing is written to storage.

  sync-roms themes palettes                   write the overview image of all the palettes and open
                                              it

  Draws one small list screen per palette, numbered, from the palette data, into the cache's
  themes/palettes.png (the path is printed) and opens it in the default viewer. The card editor's
  theme palette picker shows the same panels as its previews.

  sync-roms themes publish [STYLE...] [--dry-run]
          [--yes]
      put them in storage

  Builds as above, then makes each theme's os/spruceos/themes/<theme>/ match the build (write
  profile): uploads the files whose content changed and deletes the files the build no longer
  makes, after one confirmation. Only the themes built this run are touched. Each file's hash is
  kept in os/spruceos/custom-themes.json, so an unchanged rebuild uploads nothing and a failed
  upload is retried next time. A custom theme's name is reserved: an existing folder of that name
  is adopted (every file uploaded, the others deleted), except a theme `themes update`
  downloaded, which is left alone (exit code 1). `themes pick` and sync then treat it like any
  other theme. Other machines see custom themes a publish added or removed after
  `sync-roms cache update`.
""",
    "download": """
  sync-roms download pico8 [-N, --count N] [--dry-run] [--yes]
      add the BBS Featured carts to storage's pico8/

  Reads every page of the Lexaloffle BBS Featured PICO-8 listing (--count N: stops after N carts to
  add or upgrade), lists the carts storage doesn't have and those the BBS has a newer revision of,
  and asks once (write profile; without a terminal it needs --yes). Each cart goes to
  pico8/<BBS file name> with its title and author in scrapes/pico8/metadata.json. An upgrade
  removes the old revision, moves its metadata and scraped media to the new name and points your
  cards, Surprise history and collections at it.
  Carts in ignored.json are skipped.
  Requests go one at a time; the first HTTP error stops it, keeping what was added.
""",
    "ports": """
  sync-roms ports search [TEXT...] [-m, --needs-data | -e, --ready] [-R, --refresh] [-n] [-y]
      find ports in PortMaster's catalogue and pick ones to download
  sync-roms ports download [ZIP...] [-U, --update] [-R, --refresh] [--dry-run]
      put PortMaster ports in storage's ports/
  sync-roms ports done CARD PORT... [-x, --undo]
      say the card already has the ports' game data (--undo: it doesn't)
  sync-roms ports needed
      list the ports still waiting for game data

  search lists the aarch64 ports whose title, zip name, genres or description hold every word of
  TEXT, one row each (title, zip, genres, size; "needs game data" for a port you must add files
  to, "in storage" for one storage has). --needs-data keeps only the ports that need game data,
  --ready only the ready-to-run ones. With a terminal (and without --yes) you pick ports with the
  space bar and the ones storage lacks are downloaded as `ports download` does; otherwise the rows
  are only printed. Both end by listing ports in storage that have a newer version.

  Each ZIP is a port's zip name in PortMaster's catalogue (celeste.zip, or just celeste; only ports
  that run on aarch64). Its zip goes to ports/<zip>, each runtime it needs that storage lacks to
  os/portmaster/runtimes/, and its title and facts to scrapes/ports/metadata.json, all checked
  against the catalogue's md5 (write profile). A zip storage has is skipped; --update replaces it
  when the catalogue has a newer version, and --update with no ZIP updates every such port. An
  unknown name, a failed download or an md5 mismatch is warned about and the rest go on (exit 1).
  The catalogue is cached for a day; --refresh fetches it again.

  done records in cards.json that CARD's PORT (a folder name or zip name) already has its game data,
  so a sync stops asking for it, and takes the card off the needed list; --undo forgets that.
  needed lists every port waiting for game data (title, instructions, where in storage to put the
  files, the cards), and drops the ones storage now has data for. Neither takes --dry-run.
""",
    "exo": """
  sync-roms exo import [TORRENT] [--dry-run] [--yes]
      bring storage in line with a stored eXo torrent

  TORRENT is a torrent stored in os/exo/ (a name, with or without .torrent, read from storage
  itself) or a local .torrent file; with neither, pick one from the stored torrents the storage
  cache lists (one put there since shows after `sync-roms cache update`). It compares the torrent
  with storage (as `exo gaps`) and downloads only the files storage lacks or holds at another size,
  with aria2c, into a staging folder in the data folder's cache, in batches of at most 100 GiB
  that leave 10 GiB of the disk free. Each batch is imported, then its uploaded files leave the
  staging folder; a failed or interrupted run keeps the rest there, and the next run resumes those
  downloads (aria2c checks what is staged). Game zips go to the system's folder unchanged (eXoDOS
  dos/, eXoScummVM scummvm/, eXoWin3x windows3x/, eXoWin9x windows9x/ flat from its year folders,
  eXoAppleIIGS apple2gs/), every other file to os/exo/<torrent name>/<its path in the torrent>
  (.bat files, Content/LaunchBox.zip and Content/Dependencies/ left out; eXoDREAMM's and eXoIF's
  games too), and manifest.json there, the record of what the torrent put in storage, is written
  after each batch. eXoDOS and eXoWin3x games get their DOSBox config converted for DOSBox Pure
  in os/dosbox/conf/ (every game's when the metadata zip changed; only configs whose text
  differs are written). eXoScummVM games get their version and ScummVM id in
  os/scummvm/games.json (the Mac's ScummVM detects it: `brew install --cask scummvm-app`). Two
  eXoWin9x games with the same file name are warned about and only the first is imported.

  Files the manifest lists that the torrent no longer does are deleted, with their configs and
  games.json entries, once every batch went well (never a file another torrent's manifest in
  os/exo/ lists). A deleted game matched to a new one of the same
  title (the parts in brackets aside) is a rename: the list of renames, all checked, carries the
  kept ones' tags, collections, card picks and scrapes to the new zip; the other deleted games'
  references are removed. After a report and the checks for aria2c and ScummVM, it shows the
  list of renames and asks once (--yes answers it and takes every rename; without a terminal and
  --yes it exits 2); --dry-run stops after the report. Then it offers to
  scrape the new games and, for eXoDOS and eXoScummVM, `exo tags`. A rerun right after says
  Nothing to do. Exits 1 when a download or upload failed, 2 without aria2c
  (`sync-roms install`), 3 when storage can't be read or written or a file doesn't fit on the disk.

  sync-roms exo gaps [TORRENT]
      list what a stored eXo torrent has that storage lacks

  TORRENT is as for `exo import`. It compares the torrent's files with storage only, no unpacked
  drive, and lists five sections: Missing games (zips absent from the system's folder), Different
  size (games and files held at another size), Missing files (archive files absent from
  os/exo/<name>/), Would be deleted (files the torrent dropped since the stored manifest) and Name
  collisions (two game zips of one file name in eXoWin9x's year folders: only the first is
  imported). Writes nothing; exits 0 when nothing is listed, 1 otherwise, 3 when storage can't
  be read.

  sync-roms exo update [--dry-run] [--yes]
      refresh the eXo torrents in storage from retro-exo.com

  Downloads the seven eXo torrents (eXoDOS, eXoWin3x, eXoWin9x 95-97, eXoIF, eXoScummVM,
  eXoDREAMM, eXoAppleIIGS) from retro-exo.com and writes the ones that are new or differ from
  os/exo/<name>.torrent, saying updated, new or unchanged for each. Then asks, for each written
  torrent, whether to run `exo import` on it (--yes answers yes; without a terminal and --yes it
  lists the commands to run instead); an import that fails doesn't stop the others. --dry-run
  downloads and compares but writes and imports nothing. Exits 1 when a download, a torrent or an
  import failed, 3 when storage can't be read or written (after listing the import commands of
  the torrents already written).

  sync-roms exo tags [TORRENT ...] [--dry-run] [--yes]
      suggest tags and collection picks from eXo's metadata

  TORRENT is as for `exo import`; with none, every stored eXoDOS and eXoScummVM torrent. Reads
  each pack's LaunchBox XML from the archive copy in storage
  (os/exo/<name>/Content/XODOSMetadata.zip or XOScummVMMetadata.zip) and matches its games to
  the zips in storage's dos/ and scummvm/. Each game's series and genres suggest tags through
  the repo's exo-tags.json (genres only for a game ScreenScraper gave no genre), creating a new
  tag the first time one is kept; a series also suggests the game for a collection of that name.
  Tags a game has or turned down aren't suggested, and the eXo values exo-tags.json doesn't list
  are reported. After the counts, one list of every suggestion, all checked: the checked ones
  are added and the others turned down (tags.json's declined, and ~/.sync-roms/exo-declined.json
  for collection picks), so a rerun only suggests what is new. --yes takes every suggestion
  without the list (without a terminal and --yes it exits 2); --dry-run stops after the counts.
""",
    "play": """
  sync-roms play [SYSTEM] [GAME ...] [--yes]
      pick a game from storage and run it on this computer

  SYSTEM is dos, windows3x, scummvm, apple2gs, if or dreamm. With a game name that matches one
  game it starts it; otherwise a picker (a terminal is needed) or, without one, the list of
  matches. The game is unpacked once into the local library, <data folder>/play/<system>/<game>/,
  and saves stay there. Reads storage only.

  PICKER KEYS
   Enter play · i install without playing · e edit an installed DOS or Windows 3.x game's local
   play.conf ($VISUAL, $EDITOR, else the system's text editor; kept until a reset) · s filter menu
   (system, tags, local only) · c clear the filters · t tags · R reset (asks first) · / search
   Size column: 📦 the size in storage, 💾 the size on this computer (installed). Status column:
   ✓ installed, ⟳ changed in storage since.

  OFFLINE
   When storage can't be reached (an unmounted share, an unreadable bucket) the picker lists only
   the local games ("storage unreachable: local games only"; tags and install are off). An
   installed game starts without storage; one unpacked by an older version needs one launch (or i)
   with storage reachable first.

  sync-roms play check
      show which emulators are installed (with the install command for the missing ones) and the
      local library

  sync-roms play reset SYSTEM GAME [--yes]
      delete a game's unpacked copy (and its saves); matched against the local library, so it works
      offline; with no match it prints "0 unpacked games match" and lists nothing.
      --yes only affects reset (it skips the question); there is no --dry-run
""",
    "flash": """
  sync-roms flash [--dry-run]                 write a Knulli, BaseOS, muOS, ROCKNIX or OakMoss image
                                              to an SD card (macOS only)

  Pick a firmware (only when storage's os/ has images of more than one: Knulli or BaseOS, muOS,
  ROCKNIX, OakMoss), then a device, then an image from storage's os/knulli/knulli-*.img.gz or
  os/baseos/baseos-*.img.zip (the ones matching the device first, newest first),
  os/muos/muos-*.img.gz (muOS image names aren't documented, so they are never matched) or
  os/rocknix/ROCKNIX-*.img.gz (not the update .tar files; matched by the device's SoC image, H700
  devices matching both DDR3 and DDR4: pick the one for your device's RAM) or
  os/oakmoss/oakmoss-*.img.xz (not the .omupd files; matched by the device name in the file), then
  an external SD card (shown with its volume names); the boot disk and the disks holding the temp
  folder or storage are never offered, and flash stops if it can't tell which disks those are. Type
  the disk id (disk4) to confirm: --yes never skips that. --dry-run stops there. The image is copied
  to a local temp folder (free space is checked first); right before writing, the card must still be
  the same disk (id, size and name). Then `sudo dd` writes it, decompressed (gz, xz or zip) on the
  fly, with 4 MiB blocks (sudo may ask for your password before downloading and writing). Last, the
  temp folder is removed and the card is ejected; after a failure it is unmounted instead, so you
  can retry.
""",
    "format": """
  sync-roms format [--dry-run]                erase an SD card as exFAT or FAT32 (macOS only)

  Pick an external SD card (shown with its volume names; the boot disk and the disk holding storage
  are never offered), a filesystem (exFAT or FAT32), then a label: your card names, then the layout
  names uppercased, or type your own. Labels are at most 11 characters, and FAT32 labels are
  uppercase; longer ones are left out of the list, and a typed one with characters the filesystem
  doesn't allow is asked again. Type the disk id (disk4) to confirm: --yes never skips that.
  --dry-run stops there and shows the command. Right before erasing, the card must still be the
  same disk (id, size and name). Then `sudo diskutil eraseDisk <FS> <LABEL> MBR <disk>` erases it
  (sudo may ask for your password). The card is left mounted.
""",
    "unmount": """
  sync-roms unmount [--dry-run]                tidy an SD card, then unmount it (macOS) or
                                               eject it (Windows; not on Linux)

  Lists the mounted external SD cards (disk id, size, name and volume names; never the disk holding
  storage), then runs the end-of-sync tidy on each volume of the one you pick:
  .metadata_never_index, .fseventsd/no_log and, on macOS only, the ._ files macOS leaves, plus the
  sudo mdutil offer when Spotlight is on. Ctrl-C skips the rest of that volume's tidy. Last, on
  macOS `diskutil unmountDisk` unmounts the card; on Windows the Shell's Eject verb ejects the
  removable USB/SD drives (no admin rights).
""",
    "mount": """
  sync-roms mount [--dry-run]                 mount again an SD card that was unmounted but not
                                              pulled out (macOS only; on
                                              Windows, re-insert the card)

  Lists the external SD cards with no volume mounted (never the disk holding storage), then runs
  `diskutil mountDisk` on the one you pick, so you don't have to pull it out and put it back after
  unmount or a sync. An ejected card (as flash leaves it) is gone from the list: that one has to be
  put back in.
""",
    "edit": """
  sync-roms edit                              main menu: Cards, Tags (saved to storage),
                                              Collections, Device systems

  ? in any list shows all its keys. In a card's system list: Enter opens a system's games, f makes
  it a full system, l picks collections, S opens the settings menu (Surprise, theme, collections,
  RetroAchievements, RAOfflineProxy, Kids Mode, Syncthing), D clears the card. After / in any
  list, Enter keeps the filter and goes back to moving; Esc clears it. Ctrl-C while an editor is
  busy between two lists ("Working...") stops it when that step ends, as Ctrl-C in a list does;
  another Ctrl-C a second or more later, with the step still running, quits at once, and unsaved
  changes in the open editor are lost.
""",
    "cards": """
  sync-roms cards [list] [-A, --all] [-j, --json]  list is the default; guest cards are
                                              hidden unless -A, --all
  sync-roms cards new NAME -d, --device ID|full -l, --layout NAME [-S, --size 512GB]
  sync-roms cards set NAME [-d, --device ID|full] [-l, --layout NAME] [-S, --size 512GB]
  sync-roms cards rename OLD NEW
  sync-roms cards layout [CARD] -l, --layout NAME [--dry-run] [--yes]
      move the card's ROMs, BIOS and saves to another layout's folders
  sync-roms cards install [CARD] [--dry-run] [--yes]
      put storage's newest spruceOS on a spruce card: a clean install: deletes all but Roms, then
      unpacks it
  sync-roms cards clean [CARD] [--dry-run] [--yes]
      delete the media other layouts' scrapes left in the card's ROM folders
  sync-roms cards delete NAME [--yes]
  sync-roms cards copy SRC DST                merge SRC's games, excluded and collections into
                                              DST (not surprises); skips systems DST can't play
  sync-roms cards export FILE [--yes]         surprises and collections go into the file as plain
                                              games; asks before overwriting FILE (--yes overwrites;
                                              without a terminal it needs --yes)
  sync-roms cards import FILE                 keeps size, device, layout, games and excluded;
                                              Surprise off; r renames, p prefixes all

  CARD (layout, install, clean) is a saved card's name or its mounted folder (default: the
  current directory).

  A card is a folder name (the card root's basename) with a remembered device, firmware and games.
  new, set, rename, delete, copy, export and import take --dry-run (-n): they say what they would do
  and save nothing.
""",
    "saves": """
  sync-roms saves stash [CARD] [-t, --retroarch DIR] [-u, --user NAME] [--dry-run]
      copy picked saves and states off the card into storage
  sync-roms saves apply [CARD] [-t, --retroarch DIR] [-u, --user NAME] [--dry-run]
      copy picked stashed ones onto the card
  sync-roms saves manage [-u, --user NAME] [--dry-run] [--yes]
      inspect, move and delete stashes
  sync-roms saves serials [--dry-run]
      fetch the Redump serial lists of the PS1, PSP and PS2 into storage
      (scrapes/<system>/serials.json), which name a standalone emulator's saves after
      the storage ROM

  CARD is the card's mounted folder (default: the current directory); it needs a layout
  (`sync-roms cards set NAME --layout`). An Android card (esde, not windows-pc) is reached
  over wireless adb instead: CARD is its name, or with no CARD (and the current folder isn't a card)
  a device is picked from those adb sees, the last row walking through pairing a new one (Wireless
  debugging). It needs adb (brew install android-platform-tools). The card's SD card is remembered
  (android_volume) so it's found in any device. RetroArch must be closed on the device (it asks you
  to, then checks again); its save and state folders are read from its retroarch.cfg. apply copies
  onto a temp copy, then pushes the files it wrote; --dry-run never writes to the device. A name of
  another layout's card fails: pass its mounted folder. stash lists the card's games that have
  saves or states (RetroArch's .srm, .rtc, .state, .stateN, .state.auto and their .png; over adb
  also Dolphin, PPSSPP, ARMSX2, Azahar, WatermelonDS, DuckStation and M64Plus FZ, see
  https://github.com/kelsin/sync-roms/wiki/Emulator-saves), sorted by name, and
  copies every file of the picked games into storage, at
  saves/<user>/<system>/<game>/<card>/ (with stash.json): one stash per game per card, replaced
  by the next stash of that card once the new files are in storage. <user> is your login name or
  --user NAME. On layouts sorted by core a save whose game isn't on the card is
  skipped; on Knulli and ROCKNIX the folder gives the system (on ROCKNIX, where saves sit beside the
  ROMs, a save or state whose game isn't in the system's ROM folder is skipped too). apply lists the
  stashes of systems the card syncs (one per game, sorted by name) and copies each into its own
  emulator's folders on the card; a stash whose emulator isn't set up there can't be picked, and
  each emulator must be closed first. A different file already there is only overwritten
  after you confirm (default yes); identical ones are skipped. A stash without a core going to a
  layout sorted by core asks which core folder to use (skipped with --yes). manage lists every stash
  in storage, and each card folder holding files but no valid stash.json (and files outside a card
  folder, by their folder), which can only have their files listed and be deleted. Space picks; m
  and d act on the picked stashes, else the highlighted one. Enter lists a stash's files, m moves a
  stash to another system (only RetroArch stashes; its game never changes; refused when that system
  already holds files of that game from that card), d deletes from storage after you confirm
  (default no; it can't be undone; --yes skips the question). --dry-run changes nothing and says
  what it would do.

  Layout    RetroArch folder             saves            states
  esde      RetroArch                    saves/<core>     states/<core>
  knulli    saves                        <system folder>  <system folder>
  rocknix   roms (beside the ROMs)       <system folder>  savestates/<system folder>
  onion     Saves/CurrentProfile         saves/<core>     states/<core>
  allium    Saves/CurrentProfile         saves/<core>     states/<core>
  spruce    Saves                        saves/<core>     states/<core>
  muos      MUOS/pickles                 sram/<core>      state/<core>
                                                          (Pickles, not RetroArch)
  emudeck   Emulation/saves/retroarch    saves/<core>     states/<core>
  nextui    (card root)                  Saves/<TAG>      .userdata/shared/<TAG>-<core>
                                                          (MinUI .sav naming)

  --retroarch DIR   read or write that folder instead of a mounted card's RetroArch folder (not over
                    adb): the real folder EmuDeck's symlinks point to, or a copy of an Android
                    device's RetroArch folder.

  nextui: apply renames saves to MinUI's Game.gba.sav (from the card's ROM; PlayStation and saves
  with no ROM there keep their name), stash turns .sav back into .srm. States are stashed and
  applied as they are, so NextUI's own state names aren't converted.

  muos: the saves and states are Pickles' own, copied as they are; --retroarch is ignored (with a
  warning), and a Pickles stash is only applied to a muOS card, which takes no other stash.

  States only load in the core they were made with; .srm (and .rtc) saves usually work in any core
  of the system.
""",
    "devices": """
  sync-roms devices [ID] [-j, --json]

  Without an ID: every device with its chip and system count. With one: its firmwares, note and
  systems.
""",
    "layouts": """
  sync-roms layouts [ID] [-j, --json]

  Without an ID: every firmware layout with its ROMs and BIOS folders and how many devices run it.
  With one: its folders, note and the devices that run it (marked where it's their default
  firmware).
""",
    "upload": """
  sync-roms upload [DIR] [-r, --replace] [--dry-run]    upload the ROMs in DIR (default: current
                                                    directory) to storage folder of a system you
                                                    pick

  It first runs `prepare` on DIR (so archives are unzipped and disc images converted to .chd before
  they go up; it prints nothing when no folder there converts).
  The system is guessed from the folder name (-s, --system ID names it, with no picker); same-size
  files are skipped, a different size overwrites after you confirm.
  --replace makes the storage folder match DIR: renamed files are moved by content (big bucket files
  without an MD5 are compared on samples, and those renames are marked), and left-over storage files
  are listed so you tick which to delete (none are ticked at first). Uploads use the write profile
  (ROMS_WRITE_PROFILE, default 'roms').
  After files were uploaded it runs `scrape SYSTEM --all` and `scrape art SYSTEM --for both` for the
  system (a failure there only warns), so a following `refresh` has nothing to do.
""",
    "diff": """
  sync-roms diff [DIR] [-s, --system ID] [-j, --json]

  Lists the ROMs in only one of DIR and storage folder of a system you pick. Same path and size is
  the same file; the rest are matched by content (the CRCs inside zips, the bytes of other files, as
  upload --replace does). It only reads, so --dry-run is refused.
  --system ID   compare with that storage folder instead of picking one
  --json        print the result as one JSON document (needs --system unless DIR is named after a
                system)
""",
    "scrape": """
  sync-roms scrape [SYSTEM | -s, --system ID] [-A, --all] [-T, --retry] [-M, --fill-media]
      [-k, --skip-media TYPES] [--dry-run]
  sync-roms scrape match SYSTEM ROM GAME_ID_OR_NAME [-k, --skip-media TYPES] [-L, --translated]
      [--dry-run]
  sync-roms scrape review [SYSTEM]
  sync-roms scrape missing [SYSTEM | -s, --system ID] [-A, --all]
  sync-roms scrape art [SYSTEM | -s, --system ID] [-O, --for onion|spruce|both] [--dry-run]
      [-r, --replace] [-w, --workers N]
  sync-roms scrape clean [--dry-run]
  sync-roms scrape -p, --set-credentials

  Looks up every available ROM with no entry in scrapes/<system>/metadata.json on ScreenScraper and
  writes its metadata and media (and the Onion images) to storage; pico8 carts with an entry but no
  scraped picture are taken too (their BBS title and author are kept). The ROMs and how each will be
  looked up are listed first, then the most requests the run can make against what is left of
  today's quota. ROMs ScreenScraper doesn't know are remembered and skipped until --retry. Each
  batch of ROMs shows today's requests and the time elapsed and left; each ROM gets a line as it
  ends (the game it matched, how, and its media count).
  SYSTEM             only that storage folder (e.g. gba); --system ID is the same
  --retry            also look up the ROMs ScreenScraper didn't know before (ROMs whose lookup
                     failed are always tried again; non-games never are: see review) and, with
                     --fill-media, the media it didn't offer
  --all              every ROM in the storage, not just those your cards list (games, full systems)
  --fill-media       also scrape ROMs that have metadata but lack some media type in storage; their
                     existing metadata is kept. Types ScreenScraper didn't offer for a ROM are
                     remembered and not asked for again until --retry
  --skip-media TYPES comma-separated media folders not to download (covers, 3dboxes, backcovers,
                     fanart, manuals, marquees, ...); other values are refused with the list
  --dry-run          list the ROMs and the metadata and media folders that would be written; no
                     ScreenScraper credentials or requests (scrape match --dry-run needs credentials
                     and searches when given a name; a game id is not checked)
  match              say which ScreenScraper game a ROM is (a game id, or a name to search and pick
                     from), then scrape it; for a ROM that already has metadata it asks before
                     replacing the entry and deleting its old media. --translated: the ROM is a fan
                     translation: title '<name> - Translated'; an ignored ROM is taken off
                     ignored.json first. Without a terminal it needs --yes
  review             go through the ROMs ScreenScraper calls non-games or doesn't know, each with
                     its position (3 of 120): i ignore, s search under another name and scrape the
                     game picked, t search like s and scrape the pick as a fan translation, k keep
                     for later (listed after the others next time), b take back the last ignore, q
                     quit, I ignore all the rest
  missing            list every ROM with no metadata and why (non-game, not on ScreenScraper,
                     matched but not scraped, not looked up yet); nothing is looked up. --all: every
                     ROM in the storage
  art                make the Onion (PNG) and Spruce (QOI, up to three sizes) box art for the ROMs
                     that have a cover or miximage in storage (a PICO-8 cart is its own picture),
                     from the cover, else the miximage; files that exist are kept. --for picks
                     Onion, Spruce or both (default). --dry-run lists what would be made with an
                     estimated size and reads no image; --replace remakes existing files; --workers
                     N bounds the parallel downloads (default: your CPU count). Spruce art needs
                     Pillow
  clean              remove scrapes/ media and metadata for ROMs that aren't in storage at all (asks
                     first; --yes deletes without asking)
  --set-credentials  ask for your ScreenScraper username and password (saved in settings.json,
                     readable only by you; blank keeps the current value), then check them with one
                     request and show today's quota and threads, or the error (exit 1 when
                     ScreenScraper refuses them)
  A rate-limited request, a server error (HTTP 5xx) or a network failure is tried 3 more times,
  waiting 10, 20 and 40 seconds. The run stops cleanly, keeping what it finished, when
  ScreenScraper's daily quota runs out (run it again tomorrow), when ScreenScraper refuses the
  login, is closed or no longer accepts this version (the message says what to do), or when 3 ROMs
  in a row can't reach it. Ctrl-C stops it too: the ROMs that finished are uploaded and saved, it
  says how many were saved and how many are left, and it exits 130 (a second Ctrl-C aborts at once).
  Writes use the write profile.
""",
    "playlist": """
  sync-roms playlist [DIR] [--dry-run]

  Creates or fixes the .m3u of every multi-disc game ("Name (Disc 1).chd", "Name (Disc 2).chd") in
  DIR and its subfolders. Playlists whose files are all missing are deleted (asks first). Local
  only.
""",
    "prepare": """
  sync-roms prepare [DIR] [--dry-run] [--yes]

  Unzips (7z, or unar for .rar) every .zip/.7z/.rar, and the archives inside them, and converts each
  disc image (.cue, .gdi, .toc, .iso) to a verified .chd (Xbox .iso to xiso, Xbox 360 .iso to .zar),
  per the `chd` key in systems.json of the system whose folder it is in. Archives and images are
  removed once their chd verifies, then the .m3u playlists are fixed. It unpacks archives
  in the system temp folder when it is on another drive with room, else beside themselves; as many
  files convert at once as there are CPU cores and free space for, biggest first. The progress bar
  goes by size, with the rate and time left, and each file's result shows as it finishes. Before it
  starts it asks to convert N files and remove the originals (default yes; --yes goes ahead, no
  terminal exits 2). Inside a saved card's folder it first warns that the next sync downloads the
  archives again and asks (default no, so --yes or no terminal stops it). Inside the storage folder,
  once a file converts, it ends by saying to run `sync-roms cache update`. Needs 7z, chdman and, for
  Xbox, extract-xiso and, for Xbox 360, iso2zar (see `install`).
""",
    "install": """
  sync-roms install

  brew install the 7z (sevenzip), unar, chdman (rom-tools) and aria2c (aria2) that `prepare` and big
  downloads use, and say how to build extract-xiso and iso2zar. `doctor --fix` runs it when one of
  those four is missing.
""",
    "config": """
  sync-roms config show                 the effective bucket, endpoint and profiles, and
                                        where each came from; other saved settings follow (accounts
                                        and passwords as `(set, not shown)`)
  sync-roms config path                 the data folder
  sync-roms config set NAME VALUE       save one setting in settings.json
  sync-roms config unset NAME           remove it (back to its default)
  sync-roms config import [CARD]        save a card's own settings (spruceOS or Knulli
                                        preferences) in settings.json
  sync-roms config apply [CARD] [--dry-run] [--yes]   apply the saved settings to a spruce, Knulli
                                                      or EmuDeck card or an Android device
  sync-roms config push USER@HOST [--dry-run]   copy settings.json and the collections to a
                                                SteamOS device over SSH
  sync-roms config syncthing-login      ask for the Syncthing web UI user and password and save
                                        the login's bcrypt hash as syncthing_gui (needs htpasswd)
  sync-roms config ca                   make the local CA (`.local` names only) and trust it here
  sync-roms config cert CARD            make the certificate for CARD's `<name>.local`
  sync-roms config certs                list the local CA and saved certificates, with expiry
  sync-roms config 1password            add every device certificate's https://<name>.local:8384
                                        to the syncthing_gui_1password item (needs op)

  NAME is bucket, root, endpoint, profile, write_profile, screenscraper_user or
  screenscraper_password (text), eject, storage_cache_declined or syncthing (true or false),
  surprise_ttl_days (a positive number of days) or surprise_excluded_systems (comma-separated system
  ids, e.g. gba,snes). root must be an absolute path (~ is expanded). The password is saved
  but never printed; `scrape --set-credentials` asks for it without echoing it. pages_repo (text) is
  the git URL `site publish` pushes to (default git@github.com:kelsin/sync-roms.games.git).
  rom_base (text) is the http(s) URL of a WebDAV share of storage (e.g.
  https://192.168.68.98:5006/roms): the local collections and games pages then link each game to its
  file there.
  cdn_bucket, cdn_url, cdn_endpoint and cdn_profile (text) name the R2 bucket that holds the site's
  pictures: its name, its public base URL, its S3 endpoint and the AWS profile with its keys
  (default roms-cdn).
  syncthing_gui_1password (text) is the private link of your 1Password item for the Syncthing web UI
  login (Copy private link): each new device certificate adds https://<name>.local:8384 to it as a
  website, through the op CLI (brew install 1password-cli); `config 1password` adds them all.
  github_token (text, never printed) is a GitHub personal access token, sent with sync-roms's GitHub
  API requests (the release checks of drivers, themes, Quests, Obtainium, Syncthing and the ES-DE
  theme, and tools/dats.py) so they get the signed-in rate limit; public repos need no scopes.

  ra_mode (Manual, Disabled, Casual, Softcore or Hardcore), ra_username, ra_password and ra_api_key
  (text, the last two never printed), ra_offline_proxy and ra_proxy_stats (true or false): the
  RetroAchievements settings written into a spruce card or an Android device's
  Saves/spruce/spruce-config.json. Set them with `config set`; `config import` doesn't read them
  from the card.

  config push USER@HOST copies settings.json, without bucket, root, endpoint, profile,
  write_profile, eject, storage_cache_declined and the cdn_* settings (the device keeps
  its own), and every
  collection to the device's data folder over ssh (BatchMode, so an SSH key must already work);
  the device's other settings and collections are made to match this machine's (its previous
  settings.json is kept as settings.json.bak). It lists the settings and collections it adds,
  changes or removes, by name only; --dry-run stops there.

  config import takes CARD (a card name from cards.json, found at /Volumes/<name> or, on
  Windows, by its drive label; or the card's folder; default the current folder) and picks what
  to import from the card's saved layout (spruce or Knulli). For a spruce card it copies the
  current values of the spruceOS settings that are your preferences (emulator, in-game menu,
  button, boot and network options; not hardware, LED, battery, audio or proxy ones) from
  Saves/spruce/spruce-config.json into settings.json's
  spruce_settings, merged with what is there. It lists the settings identical to the saved ones and
  those that differ or are new, then asks Yes (all of them), No or Pick (one by one); no answer is
  assumed, and with no terminal input nothing is saved. Every sync of a spruce card then sets those
  that the card's file already has. spruce_settings isn't a `config set` name: import it, or edit
  settings.json by hand ({"section": {"key": value}}, values as the card holds them).

  For a Knulli card it copies the allowlisted preferences (shaders, scaling, rewind, autosave, quick
  resume, the RetroAchievements display options, language and timezone) from system/knulli.conf into
  settings.json's knulli_settings. knulli_settings isn't a config set name: import it, or edit
  settings.json by hand ({"key": "value"}).

  config apply sets the saved settings without a sync. A mounted spruce card (CARD as for import)
  gets the spruceOS settings, WiFi networks and Syncthing settings a sync writes. A mounted Knulli
  card gets the RetroAchievements login, WiFi networks, hotkey scheme and knulli_settings in
  system/knulli.conf. An Android device
  over adb (CARD naming an Android card, or none to pick the device) gets RetroArch's and ES-DE's
  settings (RetroArch Cloud Sync turned off, its overlay folder pointed at the card's
  Bezels/retroarch when storage has bezels for the device) and its APKs installed or upgraded,
  except those that don't fit the device. An EmuDeck card's folder (CARD, the folder that holds
  Emulation/, or run from it), on the Steam Deck or Steam Machine itself, gets RetroArch's settings
  (not its save folders or hotkeys, which EmuDeck sets), ES-DE's cores and Syncthing for RetroArch's
  save and state folders; it warns when EmuDeck's Cloud Saves are on or a core override moves them.
  --dry-run lists every setting, changed or not; --yes skips the questions.
""",
    "cache": """
  sync-roms cache [update [-f, --full]]

  Every command reads what storage holds (file names, sizes and, for a bucket, ETags) from a cache
  in ~/.sync-roms/cache/storage-cache.json; only the files themselves are downloaded from storage.
  Nothing refreshes it on its own: sync-roms's own uploads, moves and deletes keep it up to date,
  and after changing storage any other way run `sync-roms cache update`.

  cache          where the cache was read from, when it was last updated, and its files and size per
                 folder
  cache update   read storage again: one listing of a bucket, or a walk of a folder that lists only
                 subfolders whose modification time changed and stats only files the cache doesn't
                 have; the rest keep their cached files and sizes. This relies on storage changing a
                 folder's modification time when a file is added, removed or renamed in it; a change
                 made in the last few minutes is picked up on the following update
  --full         in a folder, list every subfolder and stat every file: covers files replaced under
                 the same name and anything a folder's modification time didn't show (a bucket
                 listing is the same either way)

  With no cache for the storage in use, the first command that reads storage offers to build it.
  Saying no is remembered (storage_cache_declined in settings.json), and commands then list storage
  each run.
""",
    "storage": """
  sync-roms storage clean [--dry-run] [--yes]

  Delete the files macOS leaves in storage (a share mounted on a Mac, or files copied from one):
  ._ AppleDouble files and .DS_Store. sync-roms never lists, caches or syncs them. It reads
  storage itself (one listing of a bucket, or a parallel walk of a folder that skips .Trashes,
  .Spotlight-V100 and .fseventsd), never the cache, and never touches .part files.

  It lists a few of them and asks once (default yes). --yes deletes without asking, and without
  a terminal it exits 2 unless --yes is given. --dry-run lists them all and deletes nothing.
  Exits 1 when any delete failed, 3 when storage can't be read.
""",
    "refresh": """
  sync-roms refresh [-f, --full]

  Runs, in order, stopping at the first that fails:
    sync-roms cache update
    sync-roms scrape --all
    sync-roms collections retitle
    sync-roms scrape art --for both
    sync-roms site update

  --full also runs the slow steps: storage clean, a full cache update and scrape clean. The
  steps become:
    sync-roms storage clean
    sync-roms cache update --full
    sync-roms scrape --all
    sync-roms scrape clean
    sync-roms collections retitle
    sync-roms scrape art --for both
    sync-roms site update
  No step has --yes built in: the steps ask what they ask when run on their own (scrape --all
  confirms the scrape; storage clean and scrape clean confirm their deletes), and without a
  terminal those three exit 2 and stop refresh. `refresh --yes` passes --yes to every step.
""",
    "doctor": """
  sync-roms doctor

  Checks the AWS profile and storage access, the tools `prepare` needs, and that your data files
  parse.
""",
    "guide": """
  sync-roms guide

  Opens the device setup guide in your browser: the apps to install and the frontend, RetroArch and
  emulator settings to change after a card is synced. Pick a device and layout at the top of the
  page.
""",
    "syncthing": """
  sync-roms syncthing [CARD]

  Prints a device's Syncthing web UI address, https://<host>.local:8384, and opens it in your
  browser. With CARD it is that card's device (spruce or Android; no adb). Without it, it is the
  Android device connected over adb (wireless debugging devices on the network are connected
  first), named by the device name `config apply` gives it; with several, pick one (Esc opens
  nothing). A device with no name yet is skipped: run `config apply` for its card. Exits 1 when
  no connected device has a name.
""",
    "resync": """
  sync-roms resync [CARD] [--dry-run] [--ask] [--yes] [-d, --device ID|full] [-l, --layout NAME]
      [--no-delete] [--no-clean] [--no-eject]

  The same as `sync`, without the two interactive picks: every current surprise is kept (empty
  slots are still filled) and the card editor is not opened, so the card's games stay as they are.
  Everything else a sync does (downloads, deletions after you confirm, scrapes, collections,
  themes, apps, eject) runs as usual. See `sync-roms help sync` for the flow and the options.
""",
    "estimate": """
  sync-roms estimate [-l, --layout ID] [-j, --json]

  Plan a NAS or card size: an interactive list of every system, all on to start, with a live
  total of the enabled systems. Without --layout that is everything storage holds for them
  (every ROM file, all scraped data and the BIOS files, ports included); with --layout, the
  systems the layout syncs as full systems (ROMs, the layout's scrapes and BIOS). Space toggles
  a system; D dual screen, C disc, R cartridge, H handheld, M arcade, P computers, E engines
  and 2-8 a generation; B this row's generation and below; A all, N none. Enter prints the
  summary, Esc quits. Without a terminal or with --json it summarizes every system (--json has
  "layout": null without --layout). Writes nothing (--dry-run is accepted and changes nothing).
""",
    "check": """
  sync-roms check [-b, --bucket-keys]

  Validates cards.json, surprises.json, device-systems.json, storage's tags.json and your
  collections: bad JSON, unknown systems, devices, tags and art, tags without a name or emoji or
  sharing one. Exits 1 if anything is wrong. Tags with no games, each system's untagged games,
  genre-tags.json ids that aren't tags and a card's leftover "sets" are noted without failing.
  --bucket-keys also reports every game, file or variant storage lacks (read-only profile). It
                goes by the storage cache: run `sync-roms cache update` first, since a stale cache
                reports files that are there.
""",
    "completion": """
  sync-roms completion bash|zsh|fish
  sync-roms completion list cards|systems|devices|layouts

  Prints a completion script, e.g.  sync-roms completion zsh > ~/.zfunc/_sync-roms
  list prints those names one per line (the scripts call it; handy for --card, --system, --device
  and --layout).
""",
}


ARCADE_SET_BUCKETS = {"mame", "arcade", "fbneo"}  # folders holding different romsets, each for its own core
HELP_WIDTH = 100


def _fill(text, indent):
    """text broken into lines that fit HELP_WIDTH once indented by indent (a `backticked` span stays whole)."""
    lines, cur = [], ""
    for word in re.findall(r"(?:`[^`]*`|\S)+", text):
        if cur and indent + len(cur) + 1 + len(word) > HELP_WIDTH:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}" if cur else word
    return lines + [cur]


def _row(name, usage, summary):
    """A command's two help rows (its name and usage, then its summary), wrapped under the usage and at 6."""
    pad = 20 + len(ui.green(""))
    usage_lines = [ui.cyan(line) for line in _fill(usage, 23)] if usage else [""]
    lines = [f"  {ui.green(name):<{pad}} {usage_lines[0]}", *(" " * 23 + line for line in usage_lines[1:])]
    return "\n".join(lines + [" " * 6 + line for line in _fill(summary, 6)])


def help_text(topic=None):
    if topic in TOPICS:
        name = f"🎮 sync-roms {topic}"
        head = _fill(f"{name} — {SUBCOMMANDS[topic][1]}", 3)
        head = "\n   ".join([head[0].replace(name, ui.bold(name), 1), *head[1:]])
        return f"\n{head}\n{TOPICS[topic]}"
    rows = "\n".join(_row(name, usage, summary) for name, (usage, summary) in SUBCOMMANDS.items())
    return f"""
{ui.bold('🎮 sync-roms')} — download ROMs and BIOS files from your ROM storage (an S3 bucket or a folder)

{ui.bold('USAGE')}
  {ui.green('sync-roms')} [{ui.cyan('CARD')}]                 sync a card (same as `sync-roms sync CARD`)
  {ui.green('sync-roms')} {ui.cyan('COMMAND')} [options]      one of the commands below; `sync-roms COMMAND --help` explains it
  {ui.green('sync-roms')} help [{ui.cyan('COMMAND')}]         the same as --help

{ui.bold('COMMANDS')}
{rows}

{ui.bold('GLOBAL OPTIONS')}
  {ui.yellow('-n, --dry-run')}   show what would happen, change nothing (commands that can't honor it refuse it)
  {ui.yellow('-y, --yes')}       answer prompts with their default (deleting stays "no"). In these commands
                  --yes is the confirmation, so they go ahead: `upload` (overwrites), `prepare`
                  (removes the originals), `scrape clean`, `cards clean`, `cards layout` (the old
                  layout's media), `cards install` (the card's other files), `cards delete`,
                  `cards export` (overwrites FILE), `saves manage` (deletes the picked stashes),
                  `themes publish` (stale theme files), `download pico8` (old cart revisions) and
                  `scrape match`. Without a terminal, `upload`, `prepare`, `scrape clean`,
                  `cards install`, `cards export` (over FILE), `themes publish`, `download pico8`
                  and `scrape match` exit 2 unless --yes is given
  {ui.yellow('--quiet')}         print only errors, warnings and --json data (prompts go to stderr)
  {ui.yellow('--verbose')}       also print the effective settings
  {ui.yellow('--json')}          machine-readable output for devices, layouts, diff, games list, cards list and
                  `sync --dry-run` (use --device/--layout to skip the pickers)
  {ui.yellow('--profile P')} {ui.yellow('--write-profile P')} {ui.yellow('--bucket B')} {ui.yellow('--root DIR')} {ui.yellow('--endpoint URL')}
                  override those settings for this run
  {ui.yellow('-a, --ask')}       sync: confirm the saved device/firmware instead of using it silently
  {ui.yellow('--version')}       print the version      {ui.yellow('-h, --help')}   this screen

{ui.bold('ENVIRONMENT')}
  {ui.yellow('ROMS_BUCKET')}  {ui.yellow('ROMS_ROOT')}  {ui.yellow('ROMS_ENDPOINT')}  {ui.yellow('ROMS_PROFILE')} (default roms-readonly)
  {ui.yellow('ROMS_WRITE_PROFILE')} (default roms)
  override settings.json "bucket", "root" (a folder, e.g. a mounted network share, used as storage
  instead of a bucket), "endpoint", "profile", "write_profile"; the flags above override these.
  {ui.yellow('NO_COLOR')} / {ui.yellow('FORCE_COLOR')} control colors.

{ui.bold('EXIT CODES')}
  0 done (or nothing to do, or you declined)   1 some files failed   2 bad usage
  3 setup problem (credentials, bucket, tools, bad data file)   130 interrupted

{ui.bold('EXAMPLES')}
  sync-roms /Volumes/SD                          sync the card (Windows: sync-roms D:\\)
  sync-roms sync /Volumes/SD --device anbernic-rg-35xxsp --layout knulli --yes --dry-run
  sync-roms games add gba 'Metroid*' --card SD   add games to a card
  sync-roms upload ~/roms/gba                    upload ROMs to storage

  {ui.dim('A card folder named like a command: write ./edit.')}
"""


def check_dir(path, label):
    """Fail early if `path` can't be used or created. Returns True if it must be created."""
    if os.path.exists(path):
        if not os.path.isdir(path):
            ui.fail(f"{label} {path} exists but is not a directory", 3)
        if not os.access(path, os.W_OK | os.X_OK):
            ui.fail(f"No write permission for {label} {path}", 3)
        return False
    parent = os.path.dirname(path)
    while not os.path.exists(parent):
        parent = os.path.dirname(parent)
    if not os.path.isdir(parent) or not os.access(parent, os.W_OK | os.X_OK):
        ui.fail(f"Can't create {label} {path}: no write permission in {parent}", 3)
    return True


def prepare_dirs(base, layout, dry_run, ask=True, extra=()):
    """Show, validate and (after confirmation, unless ask is False) create the layout's ROM and BIOS folders under base,
    and its RetroArch saves and states folders when the layout's retroarch says create, and each name in extra
    as a folder at base.

    Returns (roms, bios), or None if declined.
    """
    roms = os.path.join(base, *layout["roms_dir"].split("/"))
    bios = os.path.join(base, *layout["bios_dir"].split("/"))
    folders = [("💿", "ROMs", roms), ("🧠", "BIOS", bios)]
    ra = layout.get("retroarch") or {}
    if ra.get("create"):  # the folders above {core}, for RetroArch's Save Files / Save States directories
        folders += [("💾", name.capitalize(), os.path.join(base, *ra["dir"].split("/"), *ra[name].split("/{core}")[0].split("/")))
                    for name in ("saves", "states")]
    folders += [("🎮", name, os.path.join(base, name)) for name in extra]
    # check everything before asking anything
    missing = {path for _, name, path in folders if check_dir(path, f"{name} folder")}
    print(ui.bold(f"📁 {layout['label']} layout in {base}:"))
    for icon, name, path in folders:
        print(f"  {icon} {name} → {ui.cyan(path)}" + (ui.dim("  (will be created)") if path in missing else ""))
    if ask and not dry_run and not ui.confirm("Continue with these folders?"):
        return None
    for path in sorted(missing):
        if dry_run:
            print(ui.yellow(f"🧪 Would create {path}"))
        else:
            os.makedirs(path)
    return roms, bios


def tolerate_encoding():
    """Windows: a redirected stdout/stderr is the ANSI code page (cp1252), which can't print the emoji sync-roms uses;
    keep the encoding but print '?' for a character it lacks instead of crashing."""
    if sys.platform != "win32":
        return
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace")


def main():
    tolerate_encoding()
    os.environ["COPYFILE_DISABLE"] = "1"  # macOS: no ._ AppleDouble files on non-HFS volumes, also for child tools
    if not sys.stdout.isatty():  # logs and pipes get plain text
        sys.stdout = ui.PlainOut(sys.stdout)
    try:
        return sync(reset=False)
    except KeyboardInterrupt:
        print(ui.yellow("\n🛑 Interrupted"), file=sys.stderr)
        return 130
    except NoCredentialsError:
        ui.fail(f"No AWS credentials for profile '{runtime.PROFILE}'. Run: aws configure --profile {runtime.PROFILE}", 3)
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        hint = {
            "ExpiredToken": f"the session expired: aws sso login --profile {runtime.PROFILE}",
            "InvalidAccessKeyId": f"the access key is wrong: aws configure --profile {runtime.PROFILE}",
            "SignatureDoesNotMatch": f"the secret key is wrong: aws configure --profile {runtime.PROFILE}",
            "NoSuchBucket": f"bucket '{runtime.BUCKET}' doesn't exist: check --bucket, ROMS_BUCKET or {os.path.join(store.data_dir(), 'settings.json')}",
            "AccessDenied": f"profile '{runtime.PROFILE}' can't read bucket '{runtime.BUCKET}'",
            "403": f"profile '{runtime.PROFILE}' can't read bucket '{runtime.BUCKET}'",
        }.get(code, "")
        ui.fail(f"S3 said {code or 'an error'}: {e.response.get('Error', {}).get('Message', e)}" + (f"\n   → {hint}" if hint else ""), 3)
    except BotoCoreError as e:
        ui.fail(f"Couldn't reach S3: {e}\n   → check your network, ROMS_ENDPOINT, and `aws sts get-caller-identity --profile {runtime.PROFILE}`", 3)
    except OSError as e:  # e.g. the storage share dropped mid-run
        ui.fail(str(e), 1)
    finally:
        inventory.flush()
        clean.clean_dirs()
        clean.eject()
        ui.reset()  # after the card finalize, so --quiet hides it too


def list_devices(args=None):
    """Print a table of the devices (name, chip, number of recommended systems), or one device's details given its id."""
    catalog = store.load_catalog()
    return commands.show_devices(catalog["devices"], catalog["systems"], getattr(args, "device_id", None), getattr(args, "json", False))


LEAD_FLAGS = {"-n", "--dry-run", "-y", "--yes", "-a", "--ask", "-j", "--json"}  # flags that may come before the command


GLOBAL_VALUE_FLAGS = {"--profile": "profile", "--write-profile": "write_profile", "--bucket": "bucket", "--root": "root", "--endpoint": "endpoint"}
DATA_COMMANDS = {("devices",), ("layouts",), ("completion",), ("games", "list"), ("games", "export"), ("cards", "list"), ("config", "path"),
                 ("config", "show"), ("doctor",)}


def extract_globals(argv):
    """Remove --profile/--write-profile/--bucket/--root/--endpoint (set in runtime.OVERRIDES) and --quiet/--verbose from argv.
    Returns (the rest of argv, quiet, verbose)."""
    runtime.OVERRIDES.clear()
    rest, flags, i = [], set(), 0
    while i < len(argv):
        arg = argv[i]
        name, eq, value = arg.partition("=")
        if name in GLOBAL_VALUE_FLAGS:
            if not eq:
                if i + 1 >= len(argv):
                    ui.fail(f"{name} needs a value", 2)
                i += 1
                value = argv[i]
            runtime.OVERRIDES[GLOBAL_VALUE_FLAGS[name]] = value
        elif arg in ("--quiet", "--verbose"):
            flags.add(arg)
        else:
            rest.append(arg)
        i += 1
    if len(flags) == 2:
        ui.fail("--quiet and --verbose can't be combined", 2)
    return rest, "--quiet" in flags, "--verbose" in flags


def is_data_command(argv):
    """Whether the command's stdout is its result (so --quiet must not discard it)."""
    words = tuple(a for a in argv if not a.startswith("-"))
    words = tuple(canonical(w) for w in words[:1]) + words[1:]
    return words in (("cards",), ("cache",)) or any(words[:len(d)] == d for d in DATA_COMMANDS)


def sync(reset=True):
    """Run the command in sys.argv. reset=False leaves --quiet/--verbose in place for the caller to undo with ui.reset()."""
    argv, quiet, verbose = extract_globals(sys.argv[1:])
    ui.set_output(quiet and not is_data_command(argv), verbose)
    try:
        usersettings.apply_settings()
        if ui.VERBOSE:
            saved = {} if usersettings.settings_problem() else None  # like apply_settings: a bad file is doctor's to report
            for name, (value, source) in usersettings.resolve_settings(saved).items():
                ui.debug(f"{name} = {value} ({source})")
        return run(argv)
    finally:
        if reset:
            ui.reset()


def run(argv):
    lead = 0
    while lead < len(argv) and argv[lead] in LEAD_FLAGS:
        lead += 1
    word = argv[lead] if lead < len(argv) else None
    if word == "--version":
        print(f"sync-roms {__version__}")
        return 0
    if word in ("-h", "--help"):
        topic = canonical(argv[lead + 1]) if lead + 1 < len(argv) else None
        print(help_text(topic if topic in SUBCOMMANDS else None))
        return 0
    if word is not None:
        word = canonical(word)
        argv = argv[:lead] + [word, *argv[lead + 1:]]
    if word not in commands.COMMANDS | {"help"}:  # a card, or nothing: sync it
        if word is not None and not word.startswith("-"):
            commands.check_card(word)
        argv = argv[:lead] + ["sync"] + argv[lead:]
        word = "sync"
    if word in commands.COMMANDS:
        cmd = argv[lead:] + argv[:lead]  # leading global flags go after the command, where its parser reads them
        if "-h" in cmd or "--help" in cmd:
            print(help_text(cmd[0]))
            return 0
        return commands.run(cmd)
    name = argv[lead + 1] if lead + 1 < len(argv) else None  # `help [COMMAND]`
    if name is not None:
        name = canonical(name)
    if name is not None and name not in SUBCOMMANDS:
        ui.fail(f"No help for {name!r}: it isn't a command. See `sync-roms help` for the commands.", 2)
    print(help_text(name))
    return 0


def choose_card_setup(args, base, card, manifest, saved):
    """(device or None for Full, layout name, (roms dir, bios dir)) from --device/--layout, the saved setup or the picker.
    None if the user cancelled."""
    devices, layouts = manifest["devices"], manifest["layouts"]
    dirs = None
    guest = bool(getattr(args, "guest", False)) or guests.is_guest(saved)

    def extra(device, layout_name):
        return android.card_dirs(device["id"] if device else "full", layout_name, guest)

    setup = picker.saved_setup(saved, devices, layouts, card)
    if args.device or args.layout:
        setup = commands.setup_from_flags(manifest, setup, args.device, args.layout)
        print(ui.bold(f"🎛️  {ui.cyan(card)}: ") + f"{setup[0]['name'] if setup[0] else 'Full'} · {layouts[setup[1]]['label']}")
        device, layout_name = setup
        dirs = prepare_dirs(base, layouts[layout_name], args.dry_run, ask=False, extra=extra(device, layout_name))
        if dirs and not args.dry_run:
            store.save_card(card, device, layout_name)
    elif setup:
        device, layout_name = setup
        print(ui.bold(f"💾 Remembered {ui.cyan(card)}: ")
              + f"{device['name'] if device else 'Full'} · {layouts[layout_name]['label']}"
              + ui.dim("  (saved under this folder name; --ask or --device/--layout changes it)"))
        if not args.ask or ui.confirm("Use this saved setup?"):
            dirs = prepare_dirs(base, layouts[layout_name], args.dry_run, ask=False, extra=extra(device, layout_name))
    if dirs is None:
        device, layout_name = picker.choose_setup(manifest)
        dirs = prepare_dirs(base, layouts[layout_name], args.dry_run, extra=extra(device, layout_name))
        if dirs is None:
            print(ui.yellow("👋 Cancelled."))
            return None
        if not args.dry_run:
            store.save_card(card, device, layout_name)
    return device, layout_name, dirs


def total_bytes(jobs):
    return sum(j[2] or 0 for j in jobs)


def delete_extras(extras):
    """List the local ROMs (and old overlays) that are no longer wanted and, after confirming, delete them."""
    files = [p for p in extras if not os.path.isdir(p)]  # an unpacked ScummVM game's emptied folders go too, uncounted
    print(ui.bold(f"\n🗑️  {len(files)} local file(s) are no longer in the selection"))
    ui.print_head(extras, 10, indent=5)
    answer = ui.choose(f"Delete these {len(files)} local file(s) ({ui.human_size(sum(os.path.getsize(p) for p in files))})?", "ynl", "n", "y yes · n no · l list all")
    while answer == "l":
        for path in extras:
            print(ui.dim(f"     {path}"))
        answer = ui.choose(f"Delete these {len(files)} local file(s)?", "yn", "n")
    if answer == "y":
        deleted = 0
        for path in dict.fromkeys(extras):
            try:
                if os.path.isdir(path) and not os.path.islink(path):  # an unpacked ScummVM game's emptied folder
                    os.rmdir(path)
                else:
                    os.remove(path)
                    deleted += 1
            except FileNotFoundError:  # already gone (a duplicate entry, or removed meanwhile)
                pass
            except OSError as e:
                ui.failure(ui.red(f"  ❌ {path}: {e}"))
        print(ui.green(f"  🧹 Deleted {deleted} file(s)"))
    else:
        print(ui.yellow("  ↩️  Keeping them"))


def remove_samples(paths):
    """Delete spruceOS's sample files from the card, and a folder that held only them."""
    for path in paths:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            ui.failure(ui.red(f"  ❌ {path}: {e}"))
        try:
            if os.path.basename(os.path.dirname(path)) == "licenses":
                os.rmdir(os.path.dirname(path))
        except OSError:  # not empty
            pass
    if paths:
        print(ui.dim(f"  🧹 Removed {len(paths)} spruceOS sample file(s)"))


def list_kept(paths, what):
    """With --no-delete: list the files a sync would have deleted and says they stay."""
    if paths:
        print(ui.yellow(f"\n🔒 --no-delete: keeping {len(paths)} {what}"))
        for path in paths:
            print(ui.dim(f"     {path}"))


STALE_MEDIA = "media file(s) for ROMs that aren't on this card"
BLANK_MEDIA = "blank picture(s) storage no longer has"


def remove_stale_media(stale, what=STALE_MEDIA):
    """Delete the media files left for ROMs that aren't on the card (or the others what names), saying so."""
    if stale:
        print(ui.bold(f"\n🧹 Removing {len(stale)} {what}"))
        ui.print_head(stale, 5, indent=5)
    for path in stale:
        try:
            os.remove(path)
        except OSError as e:
            ui.failure(ui.red(f"  ❌ {path}: {e}"))
    if stale:
        print(ui.green(f"🧹 Removed {len(stale)} {what}"))


def report_failures(failures):
    ui.failure(ui.red(f"\n❌ {len(failures)} file(s) failed:"))
    for key, reason in failures[:20]:
        ui.failure(f"   {key}: {ui.dim(reason)}")
    if len(failures) > 20:
        ui.failure(ui.dim(f"   … and {len(failures) - 20} more"))
    damaged = [reason for _, reason in failures if reason.endswith(downloads.DAMAGED_HINT)]
    if damaged:
        ui.failure(ui.dim(f"   {damaged_advice(damaged[0])}"))
    if all(reason.endswith(downloads.STALE_HINT) for _, reason in failures):
        ui.failure(ui.dim(f"   These are gone from storage since the cache was built: run {inventory.UPDATE_HINT}, then sync again."))
    elif len(damaged) < len(failures):
        ui.failure(ui.dim("   Files already downloaded are skipped, so run the same command again to retry just these."))


def damaged_advice(reason):
    """What to do about a damaged card file system, from a DAMAGED_HINT failure reason (str of the OSError, so the
    damaged path is its quoted filename)."""
    m = re.search(r"Invalid argument: ('.*'|\".*\")" + re.escape(downloads.DAMAGED_HINT) + "$", reason)
    path = ast.literal_eval(m.group(1)) if m else None
    device = path and clean.volume_device(path)
    if not device:
        return "The card's file system is damaged: check it (First Aid, chkdsk or fsck), then sync again."
    return (f"The card's file system is damaged: close anything using the card, run diskutil repairVolume {device} (it "
            f"unmounts the card while it works), then sync again. If that doesn't fix it, delete {path} and sync again.")


@cardfs.caching()  # the card's folder listings, kept until sync changes the card
def sync_card(args):
    store.preload_repo_data()
    base = os.path.abspath(os.path.expanduser(args.base_dir or os.getcwd()))
    if not os.path.isdir(base):
        ui.fail(f"{base} isn't a folder (is the card mounted?)\n   See sync-roms --help for the commands.", 2)
    if not args.dry_run and not args.no_clean:  # first, so Spotlight doesn't index the card while the sync writes to it
        clean.stop_indexing(base)

    tree = inventory.current()
    age = f"  ·  cache updated {inventory._ago(max(0, inventory._clock() - tree.updated))}" if tree and tree.updated else ""
    print(ui.bold("🎮 sync-roms") + ui.dim(f"  {s3.access()}{age}"))
    card = store.card_name(base)
    with kids.active(card):  # a Kids Mode card's adult games are hidden from the whole sync
        return _sync_card(args, base, card)


def _sync_card(args, base, card):
    """sync_card from the card's name on."""
    print("📄 Reading the card's games list...")
    manifest = store.load_manifest([card])
    systems, layouts = manifest["systems"], manifest["layouts"]
    if not any(s["games"] or s.get("full_system") for s in systems):
        print(ui.dim(f"  {card} has no games picked: add some with `sync-roms edit`"))
    old_list = os.path.join(store.data_dir(), "games.json")  # the core list from before cards had their own games
    if os.path.exists(old_list) and store.personal_json("games.json"):
        ui.warn(f"{old_list} is no longer read; pick its games for {card} in 'sync-roms edit'.")
    cards = store.load_cards()
    saved = store.saved_card(card, cards)
    chosen_setup = choose_card_setup(args, base, card, manifest, cards.get(card))
    if chosen_setup is None:
        return 0
    device, layout_name, dirs = chosen_setup
    if args.guest and not args.dry_run:
        store.update_card(card, guest=True)
    # a friend's card: only ROMs, BIOS and scrapes are copied, and only the ROMs deselected this session are deleted.
    # Stays a guest sync for this run even when the card editor turns the flag off
    guest = args.guest or guests.is_guest(store.saved_card(card))
    interactive = not (ui.ASSUME_YES or args.json) and ui.has_terminal()
    keep_picks = getattr(args, "keep_picks", False)  # resync: no surprise picker, no card editor
    if layout_name == "spruce" and not guest:  # a card without spruceOS is offered the install first
        code = install.offer(base, card, args.dry_run, interactive)
        if code:
            return code
    layout = layouts[layout_name]
    disc_dir = layout.get("disc_dir")  # multi-disc games' discs go in this hidden folder, their playlist beside it (Onion)
    disc_folders = layout.get("disc_folders")  # each disc game goes in a folder of its own (NextUI)
    onion = layout_name in scrape_plan.ONION_LAYOUTS
    roms_dir, bios_dir = dirs
    if layout_name == "nextui" and not guest:  # folders an earlier sync named differently from NextUI move rather than download again
        for old, new in nextui_folders.migrate(roms_dir, args.dry_run):
            print(ui.dim(f"  📦 {'would rename' if args.dry_run else 'Renamed'} {old} → {new}"))
            if args.dry_run:  # plan the card as the real run will find it, with the folder already renamed
                cardfs.alias(os.path.join(roms_dir, new), os.path.join(roms_dir, old))
        cardfs.clear()
    clean_card = not args.dry_run and not args.no_clean

    def synced(all_systems):
        """The systems of all_systems this card syncs, by name: its device runs them and its layout has a folder for them."""
        return sorted((s for s in all_systems if store.system_applies(s, device, layout_name)), key=lambda s: s["name"].lower())

    dropped = []  # systems the device no longer lists: whatever they left on the card is unwanted
    if device:
        dropped = [s for s in systems if s["bucket"] not in device["systems"]]
        if device["note"]:
            print(ui.dim(f"  {device['name']}: {device['note']}"))
    unsupported = len(systems) - len(dropped) - len(synced(systems))  # of the systems the device runs
    if unsupported:
        print(ui.dim(f"  {unsupported} system(s) have no {layout['label']} folder and are skipped"))
    if guest:  # nothing on a friend's card is unwanted for being in a system the device doesn't list
        dropped = []
    systems = synced(systems)
    if layout_name == "spruce" and not guest:  # the folders an earlier sync used for a system that now uses another: all of it is unwanted
        legacy = spruce_emu.legacy_systems(systems)
        dropped += legacy
        manifest["systems"] = [*manifest["systems"], *legacy]
    if not device and not unsupported:  # as it always was: a card that syncs every system has the manifest's own list,
        manifest["systems"] = systems  # which the stale-media check reads, in name order too

    print("📏 Reading ROM sizes...")
    listings = {}  # {system id: {key: size}}, kept until the system's games change
    avail, discs, game_dirs = {}, {}, {}  # per system id: the keys to sync, their multi-disc keys, their game folders

    sized = not runtime.ROOT or inventory.current() is not None  # sizes are known up front

    def available(s):
        return avail[s["bucket"]]

    def discs_of(s):
        return discs[s["bucket"]]

    def folders_of(s):
        return game_dirs[s["bucket"]]

    def listing_of(s):
        """{key: size} of a system's bucket folder. From a root folder with no storage cache, names only (a share is slow
        to stat): a full system's files are listed, a game list needs no listing, and sizes are read for what gets synced."""
        if not sized:
            return inventory.files(s["bucket"] + "/", sizes=False) if s.get("full_system") else {}
        return store.list_system(s)

    def relist():
        """List the systems not listed yet and work out every system's keys to sync."""
        todo = [s for s in systems if s["bucket"] not in listings]
        with ThreadPoolExecutor(runtime.WORKERS) as ex:
            listings.update(zip((s["bucket"] for s in todo),
                                ex.map(lambda s: listing_of(s)
                                       if s.get("full_system") or store.listed(s) else {}, todo)))
        for s in systems:
            avail[s["bucket"]] = store.available_keys(s, listings[s["bucket"]])
            discs[s["bucket"]] = m3u.disc_keys(avail[s["bucket"]]) if disc_dir else ()
            game_dirs[s["bucket"]] = m3u.game_folders(avail[s["bucket"]]) if disc_folders else {}

    scummvm_loaded = []  # games.json, read once when a ScummVM folder on an unpack layout needs it

    def scummvm_entries():
        """games.json ({zip name: {"version", "id", "size"}}) on the layouts that unpack ScummVM games, else {}."""
        if not scummvm_loaded:
            scummvm_loaded.append(scummvm_games.load() if layout_name in scummvm_unpack.LAYOUTS else {})
        return scummvm_loaded[0]

    def scummvm_record():
        """{key: {"zip", "version", "id"}} of the ScummVM games earlier syncs unpacked: the card's scummvm field."""
        field = store.saved_card(card).get("scummvm")
        return ({k: v for k, v in field.items() if k.startswith(scummvm_games.BUCKET + "/") and isinstance(v, dict)}
                if isinstance(field, dict) else {})

    def scummvm_where(key, dest, record=None):
        """(data folder, .scummvm file) of a ScummVM game in the ROM folder dest: by the id the card field recorded,
        else games.json's."""
        rec = (scummvm_record() if record is None else record).get(key) or {}
        entry = scummvm_entries().get(key.split("/", 1)[1])
        game_id = rec.get("id") if isinstance(rec.get("id"), str) else (
            entry.get("id") if isinstance(entry, dict) and isinstance(entry.get("id"), str) else "")
        return scummvm_unpack.paths(layout_name, dest, os.path.splitext(key.split("/", 1)[1])[0], game_id)

    def unpacks(s):
        """Whether the system's games are unpacked on this card rather than copied as zips (ScummVM)."""
        return s["bucket"] == scummvm_games.BUCKET and layout_name in scummvm_unpack.LAYOUTS

    def scummvm_entry(key):
        """The key's games.json entry when it can be unpacked (a version and an id), else None."""
        entry = scummvm_entries().get(key.split("/", 1)[1])
        ok = isinstance(entry, dict) and isinstance(entry.get("version"), str) and isinstance(entry.get("id"), str)
        return entry if ok else None

    def unpacked_where(s, keys):
        """{key: (data folder, .scummvm file)} of the keys, for a system whose games are unpacked, else None."""
        if not unpacks(s):
            return None
        dest, record = os.path.join(roms_dir, s["folders"][layout_name]), scummvm_record()
        return {k: scummvm_where(k, dest, record) for k in keys}

    def unpacked_on_card(s, keys):
        """The keys of an unpacked system on the card: recorded in the card field, or a .scummvm file beside sync's file
        list."""
        where = unpacked_where(s, keys)
        if where is None:
            return set()
        record = scummvm_record()
        return {k for k in keys if k in record} | set(guests.unpacked_on_card(where))

    fetching = {}  # {system id: {key: whether it isn't on the card yet}}: the card's files don't change while editing

    def to_fetch(s, keys):
        """The keys of a system's ROMs that aren't on the card yet, for the card editor's size preview."""
        if portmaster.skip(s, layout_name):  # PortMaster installs the port zips: none goes to Roms/PORTS
            return []
        bucket = s["bucket"]
        seen = fetching.setdefault(bucket, {})
        todo = [k for k in keys if k not in seen]
        if todo:
            on_card = unpacked_on_card(s, todo)  # an unpacked ScummVM game: no zip on the card
            seen.update((k, False) for k in on_card)
            todo = [k for k in todo if k not in on_card]
            sizes = inventory.cached(f"{bucket}/") or {}
            disc_keys = m3u.disc_keys(keys) if disc_dir else ()
            folders = m3u.game_folders(keys) if disc_folders else None
            jobs = []
            for k in todo:
                try:
                    path = s3.safe_join(os.path.join(roms_dir, s["folders"][layout_name]),
                                        downloads.rom_rel(k, disc_dir, disc_keys, folders))
                except ValueError:
                    seen[k] = False
                    continue
                jobs.append((k, path, sizes.get(k)))
            need = {j[0] for j in downloads.plan_downloads(jobs, disc_dir)}
            seen.update((k, k in need) for k, _, _ in jobs)
        return {k for k in keys if seen[k]}

    def card_match(s, keys):
        """Which of keys are on the card already, for the card editor's keep key. Names match like the card does:
        case and Unicode form left out."""
        folder = s["folders"].get(layout_name)
        if not folder:
            return set()
        dest = os.path.join(roms_dir, folder)
        walks = list(downloads.walk_roms(dest, rename_temps=True))
        if disc_dir:
            walks += downloads.walk_roms(os.path.join(dest, disc_dir), rename_temps=True)
        names = {downloads.name_key(os.path.relpath(os.path.join(root, f), dest)) for root, files in walks for f in files}
        disc_keys = m3u.disc_keys(keys) if disc_dir else ()
        folders = m3u.game_folders(keys) if disc_folders else None
        return ({k for k in keys if downloads.name_key(downloads.rom_rel(k, disc_dir, disc_keys, folders)) in names}
                | unpacked_on_card(s, keys))

    relist()
    hid = kids.hidden()  # what Kids Mode hid when the listings were made
    def reload_changes(stale=()):
        """Pick up the card's games as saved now: refresh the listings for the systems that changed.
        stale: system ids whose storage folder changed this run, refreshed too."""
        nonlocal systems, saved, hid

        def picks(s):
            return s.get("full_system"), store.listed(s)
        before = {s["bucket"]: picks(s) for s in systems}
        systems = synced(store.load_manifest([card])["systems"])  # with the card's games as they are saved now
        changed = [s["bucket"] for s in systems if picks(s) != before.get(s["bucket"]) or s["bucket"] in stale
                   or kids.hidden() != hid]  # the card editor turned Kids Mode on or off: every listing is stale
        hid = kids.hidden()
        for bucket in changed:
            listings.pop(bucket, None)
        relist()
        saved = store.saved_card(card)

    seed = {}  # guest syncs: {system id: {storage key: card path}}, the storage ROMs on the card when seeded

    def reseed(reload=True):
        """Make the storage ROMs on the card (a matching name and storage's size) the card's picks, replacing the ones
        saved before: in cards.json, or in memory on a dry run. reload=False (from the card editor): only saved, so
        nothing prints or downloads under the editor; the sync reloads after it."""
        seed.clear()
        with kids.paused():  # a Kids Mode card's adult games are seeded too: hidden, never deleted, picks kept
            for s in systems:
                dest = os.path.join(roms_dir, s["folders"][layout_name])
                found = {}
                if cardfs.is_dir(dest):
                    keys = sorted(k for k in inventory.files(s["bucket"] + "/", sizes=False) if not k.endswith("/"))
                    folders = m3u.game_folders(keys) if disc_folders else None
                    unpacked = unpacked_where(s, keys)  # ScummVM games: on the card as their .scummvm file
                    named = guests.named(dest, keys, disc_dir, folders, unpacked)  # sizes only for these: a share is slow to stat
                    if named:
                        sizes = inventory.stat(sorted(named))
                        found = guests.recognized(dest, keys, sizes, disc_dir, folders, unpacked)
                seed[s["bucket"]] = found
        if args.dry_run:
            guests.apply_seed(systems, seed)
            listings.clear()
            relist()
        else:
            guests.save_seed(card, seed)
            if reload:
                reload_changes()

    splore_failed = 0
    splore_keep = set()  # a dry run: the card files the real Splore step would rename away or add
    pico8_system = next((s for s in systems if s["bucket"] == "pico8"), None)
    if layout_name == "spruce" and not guest and not keep_picks and pico8_system and (pico8_system.get("full_system") or store.listed(pico8_system)):
        # the carts Splore cached on the card go to storage (and the new ones into the card's games) before the editor
        full = pico8_system.get("full_system") and not args.dry_run

        def held():
            """Storage's pico8/ names (None when it can't be listed): a full system's picks don't change when carts are
            added, so this tells whether its listing needs refreshing."""
            try:
                with kids.paused():  # as splore.run sees it
                    return set(inventory.files("pico8/", sizes=False))
            except s3.ERRORS:
                return None
        before = held() if full else None
        splore_failed = splore.run(card, base, os.path.join(roms_dir, pico8_system["folders"][layout_name]),
                                   pico8_system, args.dry_run, splore_keep)
        stale = ["pico8"] if full and (before is None or held() != before) else []
        if not args.dry_run:
            reload_changes(stale)

    if guest:  # no Surprise: the card editor opens on the picks seeded from the card
        reseed()
        if interactive and not args.dry_run and not keep_picks:
            cardedit.edit_card(card, (device, layout_name), to_fetch, card_match)
            reload_changes()
    else:
        def on_guest():
            """F in the card editor turned the card into a guest card: this sync is a guest sync from here."""
            nonlocal guest
            guest = True
            reseed(reload=False)  # run_surprise only returns after the editor, then the picks are reloaded

        # surprises come in two steps: which ones to replace first (then the card editor, which shows the ones kept), and
        # the empty slots last, right before the sync, from every system the card's device supports, games picked or not
        surprise.run_surprise(card, (device, layout_name), systems, interactive, args.dry_run, to_fetch=to_fetch,
                              card_match=card_match, on_guest=on_guest, **({"keep_all": True} if keep_picks else {}))
        if not args.dry_run:  # the step (and the card editor it opens) may have changed the card's games
            reload_changes()
        if not guest:
            surprise.fill_surprises(card, (device, layout_name), systems, args.dry_run)
        if not args.dry_run:
            reload_changes()

    def install_apps(dry_run, wrote=None):
        """Put PICO-8 (wrote, a list, gets what it put), the Surprise app, the Quests app and RAOfflineProxy on the card. The failure count."""
        return (pico8.run(card, layout_name, base, dry_run, wrote) + onion_surprise.install(card, layout_name, base, dry_run, keep=args.no_delete)
                + spruce_quests.install(card, layout_name, base, dry_run) + raofflineproxy.install(card, layout_name, base, dry_run))

    spruce_staged = []  # the spruceOS 7z staged this sync, for the reminder at the end
    port_waiting = []  # the ports waiting for game data, for the summary at the end

    def stage_spruce(dry_run):
        """Stage boot logos, the newest spruceOS, the saved settings, WiFi networks and PortMaster ports and game data on a spruce card, and the knulli.conf settings on a Knulli card. The failure count."""
        wrote = []
        failed = spruce_bootlogo.install(card, layout_name, device, base, dry_run, wrote, keep=args.no_delete)
        failed += spruce_os.install(card, layout_name, base, dry_run, spruce_staged, keep=args.no_delete)
        wrote += spruce_staged
        failed += spruce_settings.install(card, layout_name, base, dry_run)
        failed += spruce_wifi.install(card, layout_name, base, dry_run)
        failed += quests_history.import_card(card, layout_name, base, dry_run)
        failed += spruce_syncthing.run(card, layout_name, base, dry_run)
        failed += spruce_hotkeys.install(card, layout_name, base, dry_run)
        failed += spruce_retroarch.install(card, layout_name, base, dry_run)
        failed += dosbox_conf.install(card, layout_name, base, dry_run)
        failed += knulli_conf.install(card, layout_name, base, dry_run)
        failed += spruce_splore.install(card, layout_name, base, dry_run)
        failed += portmaster.stage(card, device, layout_name, base, port_picks, dry_run, args.no_delete)[0]
        if portmaster.enabled(device, layout_name):
            ports_on_card = portmaster.installed(base)
            pending = portmaster.pending(base, port_picks, ports_on_card) if port_picks else {}
            got, port_waiting[:] = portmaster.game_data(card, base, ports_on_card, pending, dry_run)
            failed += got
            portmaster.updates(base, ports_on_card)
        if clean_card and wrote:
            clean._clean_root = base
        return failed

    if kids.enabled(store.saved_card(card)):
        print("🧒 Kids mode: adult-tagged games are left out")
        if kids.TAG not in tags.load()["tags"]:  # unreadable or untagged: nothing would be hidden
            ui.warn(f'Kids mode is on but tags.json has no "{kids.TAG}" tag: no games are hidden')
    chosen = [s for s in systems if available(s)]
    port_picks = []  # the picked port zips: PortMaster installs them from its autoinstall folder, never Roms/PORTS
    if portmaster.enabled(device, layout_name):
        port_picks = sorted(os.path.basename(k) for s in chosen if s["bucket"] == portmaster.PORTS for k in available(s))
        chosen = [s for s in chosen if s["bucket"] != portmaster.PORTS]
    deselected = []  # guest syncs: the seeded ROMs the card editor deselected, the only ROMs a guest sync deletes
    if guest:
        # Kids Mode's hidden games aren't deselected: a guest sync leaves them as they are
        picked = {s["bucket"]: set(available(s)) | (kids.hidden() & set(seed.get(s["bucket"], ()))) for s in systems}
        # x (systems_off) skips a system this sync, and a system no longer synced is never touched
        deselected = guests.deletions(seed, picked, store.systems_off(store.saved_card(card)) | (set(seed) - set(picked)),
                                      {k: v for s in systems for k, v in (unpacked_where(s, seed.get(s["bucket"], {})) or {}).items()})
    if not chosen and not deselected:
        failed = splore_failed
        pico8_wrote = []
        if not guest:
            failed += install_apps(args.dry_run, pico8_wrote)
            if onion_surprise.write_list(card, layout_name, base, roms_dir, systems, args.dry_run) and clean_card:
                clean._clean_root = base
            failed += stage_spruce(args.dry_run)
            if not args.dry_run:
                try:
                    cardfs.flush()  # the settings stage_spruce recorded, before the sync is reported done
                except OSError as e:
                    failed += 1
                    ui.failure(ui.red(f"  ❌ card settings: {e}"))
        if guest or not port_picks:  # a card whose only picks are ports had them staged above
            print(ui.yellow(f"👋 {card} has nothing to sync. Add games with `sync-roms edit`."))
        spruce_os.remind(spruce_staged)
        portmaster.summary(card, port_waiting)
        pico8.remind(layout_name, pico8_wrote)
        return 1 if failed else 0
    print(ui.bold(f"\n🔎 Checking {len(chosen)} system(s) against storage..."))

    def dest_of(s):
        return os.path.join(roms_dir, s["folders"][layout_name])

    def rom_bios_names(s):
        """The names the system's ROM-folder BIOS files have on the card."""
        return {os.path.basename(f) for f in s["bios"].get("rom_files", [])}

    rom_jobs, missing, extras, moved, renames = [], [], [], set(), []
    for s in chosen:  # picked ScummVM games this card's release can't run still sync, with a warning
        if s["bucket"] == scummvm_games.BUCKET and device is not None:  # a Full card hides and warns of nothing
            cant = sorted(k for k in scummvm_compat.hidden(layout_name, available(s), set())
                          if not unpacks(s) or scummvm_entry(k))  # no entry: the "no ScummVM id" note says so
            for key in cant[:5]:
                ui.warn(f"{names.title(key)}: this card's ScummVM ({scummvm_compat.release(layout_name)}) can't run it")
            if len(cant) > 5:
                ui.warn(f"… and {len(cant) - 5} more this card's ScummVM ({scummvm_compat.release(layout_name)}) can't run")
    # each DOS or Windows 3.x game's .conf (os/dosbox/conf/, windows3x/ inside it) goes beside its zip, where DOSBox Pure reads it
    confs = (inventory.files(dosbox_conf.PREFIX)
             if layout_name in dosbox_conf.LAYOUTS and any(s["bucket"] in dosbox_conf.PREFIXES for s in chosen) else {})
    conf_jobs = []
    # ScummVM games are unpacked on these layouts, not copied as zips: [(key, games.json entry, ROM folder)]
    unpack_games_found, no_entry = [], []
    for s in chosen:
        wanted = available(s)
        if not wanted:
            continue
        if not sized:  # sizes are read now, only for the ROMs being synced
            listings[s["bucket"]] = inventory.stat(wanted)
        have = listings[s["bucket"]]
        dest = dest_of(s)
        disc_keys = discs_of(s)
        if disc_keys and not guest:  # discs a past sync left loose go where they belong rather than being downloaded again
            moved.update(downloads.hide_discs(dest, disc_dir, disc_keys, args.dry_run))
        for key in wanted:
            if key in have and unpacks(s):
                entry = scummvm_entry(key)
                if entry:
                    unpack_games_found.append((key, entry, dest))
                else:
                    no_entry.append(key)
            elif key in have and key in seed.get(s["bucket"], {}):  # guest: where the card has it, as the card spells it
                rom_jobs.append((key, seed[s["bucket"]][key], have[key]))
            elif key in have:
                downloads.add_job(rom_jobs, key, dest, downloads.rom_rel(key, disc_dir, disc_keys, folders_of(s)), have[key])
            else:
                missing.append(key)
        conf_jobs += dosbox_conf.jobs(layout_name, s, [k for k in wanted if k in have], confs, dest)
    rom_jobs += conf_jobs
    ui.report_missing(missing, "ROM(s)")
    for key in no_entry:
        print(ui.dim(f"  {names.title(key)}: skipped, no ScummVM id in {scummvm_games.KEY}"))
    recorded = scummvm_record()

    def unpacked(key, entry, dest):
        """Whether the game is on the card as games.json and the zip say; a guest card's whenever its folder or .scummvm
        is there (a friend's card is never written into)."""
        folder, id_file = scummvm_where(key, dest, recorded)
        if guest:
            return os.path.lexists(folder) or os.path.lexists(id_file)
        return (recorded.get(key) == {"zip": inventory.tag(key), "version": entry["version"], "id": entry["id"]}
                and os.path.isfile(os.path.join(folder, scummvm_unpack.LIST)) and os.path.exists(id_file))
    unpack_todo = [u for u in unpack_games_found if not unpacked(*u)]
    unpack_bytes = sum(e["size"] for _, e, _ in unpack_todo if isinstance(e.get("size"), int))
    # systems can share a folder (Onion: WS, NGP), so a folder's expected files are the union over all of them
    # a system with nothing to sync is always scanned, selected or not: whatever it has on the card is unwanted
    chosen_ids = {s["bucket"] for s in chosen}
    dropped_dests = {os.path.join(roms_dir, s["folders"][layout_name]) for s in dropped
                     if s["folders"].get(layout_name) and not portmaster.owns_folder(s)}
    # a system's rom_files are BIOS files that go in its ROM folder (MAME-style BIOS zips), kept while it has ROMs to sync
    dest_keys, dest_discs, dest_bios, dest_folders = defaultdict(list), defaultdict(set), defaultdict(set), defaultdict(dict)
    for t in systems:
        dest_keys[dest_of(t)] += available(t)
        dest_discs[dest_of(t)].update(discs_of(t))
        dest_folders[dest_of(t)].update(folders_of(t))
        if available(t):
            dest_bios[dest_of(t)].update(rom_bios_names(t))
    pico8_dests = {os.path.join(roms_dir, t["folders"][layout_name]) for t in systems + dropped
                   if t["bucket"] == "pico8" and t["folders"].get(layout_name)}
    own_files = defaultdict(set)  # sync-roms's own files at the top of a ROM folder (ROCKNIX's Ports scripts)
    for t in systems + dropped:
        if t["folders"].get(layout_name):
            own_files[os.path.join(roms_dir, t["folders"][layout_name])].update(downloads.layout_files(layout_name, t))
    scummvm_dest = next((dest_of(t) for t in systems + dropped if t["bucket"] == scummvm_games.BUCKET
                         and t["folders"].get(layout_name)), None) if layout_name in scummvm_unpack.LAYOUTS else None
    # {stem: (data folder, .scummvm file)}, relative to the ROM folder, of the recorded games: find_extras' scummvm
    scummvm_recorded = {os.path.splitext(k.split("/", 1)[1])[0]: tuple(os.path.relpath(p, scummvm_dest) for p in scummvm_where(k, scummvm_dest, recorded))
                        for k in recorded} if scummvm_dest else None
    cardfs.clear()  # the discs moved above, and the card editor's previews listed the card a while ago
    if guest:  # no sweep of a friend's card: only what the card editor deselected
        extras = list(deselected)
    for dest in [] if guest else sorted({dest_of(s) for s in systems if (s["bucket"] in chosen_ids or not available(s)) and not portmaster.owns_folder(s)} | dropped_dests):
        extras += downloads.find_extras(dest, dest_keys[dest], onion, disc_dir, dest_discs[dest], dest_bios[dest] | own_files[dest] | (pico8.keep_in(dest, card, layout_name) | splore_keep if dest in pico8_dests else set()), renames=renames, folders=dest_folders[dest], skip_saves=saves.beside_roms(layout), scummvm=scummvm_recorded if dest == scummvm_dest else None)

    # BIOS for every system with ROMs already on the card too, even when this sync doesn't touch that system
    off = store.systems_off(store.saved_card(card)) if guest else set()  # x skips a system of a guest card, BIOS too
    bios_systems = chosen + [s for s in systems if s["bucket"] not in chosen_ids and s["bucket"] not in off
                             and downloads.has_local_files(dest_of(s), onion, rom_bios_names(s) | own_files[dest_of(s)])]
    # (bucket key, folder, path in it) of each BIOS file: in the BIOS folder, or in the ROM folder of a system with ROMs to sync
    bios_dests = {("BIOS/" + f, folder, f) for s in bios_systems for folder in downloads.bios_folders(s, layout_name, layout, bios_dir)
                  for f in s["bios"]["files"]}
    bios_dests |= {("BIOS/" + f, dest_of(s), os.path.basename(f))
                   for s in bios_systems if available(s) for f in s["bios"].get("rom_files", [])}
    bios_keys = sorted({k for k, _, _ in bios_dests})
    bios_have = (inventory.stat(bios_keys) if runtime.ROOT else inventory.files("BIOS/")) if bios_keys else {}
    bios_jobs = []
    for k, folder, rel in sorted(bios_dests):
        if k in bios_have:
            downloads.add_job(bios_jobs, k, folder, rel, bios_have[k])
    bios_paths = {p for _, p, _ in bios_jobs}  # a BIOS file owns its card path over a same-named ROM in storage
    rom_jobs = [j for j in rom_jobs if j[1] not in bios_paths]
    ui.report_missing([k for k in bios_keys if k not in bios_have], "BIOS file(s)")
    for s in chosen:  # the arcade folders hold different sets, each for its own core
        if s["bucket"] in ARCADE_SET_BUCKETS and s.get("bios", {}).get("note"):
            print(ui.dim(f"  ℹ️  {store.short_name(s)}: {s['bios']['note']}"))
    # Android cards also get storage's os/android/APKs/ files in an APKs/ folder to install from, and the Obtainium app list at the card's root
    apk_dir = os.path.join(base, "APKs")
    if layout_name == "esde" and not guest:
        android_releases.update(args.dry_run)  # the tracked APKs, kept up to date in storage first
    apk_jobs = ([(k, os.path.join(apk_dir, k[len(runtime.APKS_PREFIX):]), size) for k, size in sorted(inventory.files(runtime.APKS_PREFIX, sizes=False).items())
                 if not k.endswith("/") and not raofflineproxy.APK_NAME.fullmatch(os.path.basename(k))]  # Obtainium installs RAOfflineProxy
                if layout_name == "esde" and not guest else [])
    apk_jobs = downloads.with_sizes(apk_jobs)
    if layout_name == "esde" and not guest:
        apk_jobs += [(k, os.path.join(base, os.path.basename(k)), size) for k, size in inventory.stat_one(runtime.OBTAINIUM_LIST).items()]
    # and the device's bezels (os/bezels/<device id>/) in a Bezels/ folder
    bezel_dir = os.path.join(base, "Bezels")
    bezel_jobs = (downloads.with_sizes(bezels.jobs((device or {}).get("id"), base))
                  if layout_name == "esde" and not guest else [])
    # and the RetroArch overlays (os/overlays/<resolution>/<pack>/<system>/) of the device's resolution for the synced systems
    overlay_jobs, overlay_root, overlay_packs = [], None, set()
    if layout_name in ("spruce", "esde") and not guest and device:
        try:
            overlay_listed = overlays.listing()
            res = overlays.resolution(device, overlay_listed)
            overlay_root = overlays.card_root(layout_name, base, res) if res else None
            if overlay_root:
                overlay_jobs = downloads.with_sizes(overlays.jobs(device, {s["bucket"] for s in chosen}, layout_name, base, overlay_listed))
                overlay_packs = overlays.packs(overlay_listed)
        except s3.ERRORS as e:
            ui.warn(f"Can't list the overlays in storage: {e}")
            overlay_jobs, overlay_root, overlay_packs = [], None, set()  # prunes nothing
    # and the 3DS games' updates and DLC (os/3ds/install/) in 3DS/Install/ to install in Azahar, and their SD-card files
    # (os/3ds/sd/<title ID>/) in 3DS/sdmc/
    install_dir, sd_dir = os.path.join(base, "3DS", "Install"), os.path.join(base, "3DS", "sdmc")
    install_jobs, sd_jobs, installs_complete = (azahar.jobs([k for k, _, _ in rom_jobs], base)
                                                if "3DS" in android.card_dirs(device["id"] if device else "full", layout_name, guest)
                                                else ([], [], True))
    install_jobs, sd_jobs = downloads.with_sizes(install_jobs), downloads.with_sizes(sd_jobs)
    # and the PSP games' add-ons (os/psp/<title>/) in PSP/
    psp_dir = os.path.join(base, "PSP")
    psp_jobs = (downloads.with_sizes(psp_addons.jobs([k for k, _, _ in rom_jobs], base))
                if "PSP" in android.card_dirs(device["id"] if device else "full", layout_name, guest) else [])
    # and the suggested GPU drivers for the device's Adreno GPU, kept up to date in storage first, in a Drivers/ folder
    driver_entries = [] if guest else drivers.for_device(device, layout_name)
    drivers_dir = os.path.join(base, "Drivers")
    if driver_entries:
        if drivers.can_write():
            drivers.refresh(driver_entries, args.dry_run)
        else:
            print(ui.dim("🎮 no write access to storage: copying the drivers it has"))
    driver_jobs = downloads.with_sizes(drivers.jobs(driver_entries, drivers_dir)) if driver_entries else []

    # Onion cards also get storage's os/onion/Themes/ folders in the card's Themes/
    themes_dir = layout.get("themes_dir")
    theme_jobs = []
    if themes_dir and not guest:
        for k, size in sorted(inventory.files(runtime.THEMES_PREFIX, sizes=False).items()):
            rel = k[len(runtime.THEMES_PREFIX):]
            if k.endswith("/") or os.path.basename(rel) == ".DS_Store":
                continue
            downloads.add_job(theme_jobs, k, os.path.join(base, themes_dir), rel, size)

    theme_jobs = downloads.with_sizes(theme_jobs)
    # spruce cards get the PyUI themes of the default list and the card's current theme in Themes/
    theme_plan = None
    theme_todo = None
    if layout_name == "spruce" and not guest:
        theme_names = spruce_themes.default_list()
        theme_plan = spruce_themes.plan(card, base, theme_names, args.no_delete)
        theme_jobs = downloads.with_sizes(theme_plan["jobs"])
        theme_todo = spruce_themes.todo(theme_jobs)  # compares config contents with storage's

    rom_todo, bios_todo = downloads.plan_downloads(rom_jobs, disc_dir), downloads.plan_downloads(bios_jobs)
    apk_todo = downloads.plan_downloads(apk_jobs)
    bezel_todo = downloads.plan_downloads(bezel_jobs)
    overlay_todo = downloads.plan_downloads(overlay_jobs)
    driver_todo = downloads.plan_downloads(driver_jobs)
    install_todo = downloads.plan_downloads(install_jobs)
    sd_todo = guests.new_files(downloads.plan_downloads(sd_jobs))  # the game writes there: a card file is never overwritten
    psp_todo = guests.new_files(downloads.plan_downloads(psp_jobs))  # PPSSPP writes there too
    if not theme_plan:
        theme_todo = downloads.plan_downloads(theme_jobs)
    if guest:  # never overwrite a file on a friend's card
        rom_todo, bios_todo = guests.new_files(rom_todo), guests.new_files(bios_todo)
    if args.dry_run:  # the real run moves these first, so they are already there and not extras
        rom_todo = [j for j in rom_todo if j[1] not in moved]
        extras = [p for p in extras if not moved or os.path.join(os.path.dirname(p), disc_dir, os.path.basename(p)) not in moved]
    elif moved:
        print(ui.dim(f"  📦 Moved {len(moved)} loose disc file(s) into {disc_dir}/"))
    # card files spelled differently from storage are renamed, and unwanted ones that match a missing file are moved
    # there, before the downloads: neither is downloaded or deleted
    rom_todo, bios_todo = downloads.after_renames(rom_todo, renames, disc_dir), downloads.after_renames(bios_todo, renames)
    card_moves = [] if guest else downloads.plan_moves(rom_todo + bios_todo, {p: cardfs.size(p) for p in extras  # no ROM job goes in an unpacked ScummVM folder
                                                                              if not (scummvm_dest and os.path.commonpath([p, scummvm_dest]) == scummvm_dest)})
    moved_jobs, moved_from = {j for _, j in card_moves}, {p for p, _ in card_moves}
    bios_moves = moved_jobs.intersection(bios_todo)
    extras = [p for p in extras if p not in moved_from]
    samples = [p for p in extras if layout_name == "spruce" and downloads.spruce_sample(roms_dir, p)]  # deleted without asking
    extras = [p for p in extras if p not in samples]
    if args.no_delete:
        samples = []
    kept_extras = []  # --no-delete: the ROMs that would have been deleted
    if args.no_delete:
        kept_extras, extras = list(dict.fromkeys(extras)), []
    # the overlay files in the card's packs that it doesn't get now go through the same delete prompt
    old_overlays = overlays.stale(overlay_root, {p for _, p, _ in overlay_jobs}, overlay_packs) if overlay_root else []
    kept_overlays = old_overlays if args.no_delete else []
    if not args.no_delete:
        extras += old_overlays
    rom_todo, bios_todo = [j for j in rom_todo if j not in moved_jobs], [j for j in bios_todo if j not in moved_jobs]
    es_dir = frontend.esde_dir(layout_name, base)
    # EmuDeck's ES-DE is on this computer: the card's gamelists and collections go there only when it uses the card's ROMs
    esde_problem = (frontend.emudeck_problem(base, os.path.join(base, *layout["roms_dir"].split("/")))
                    if layout_name == "emudeck" else None)
    stale_es_dir = None if esde_problem else es_dir
    warned = []

    def skipped(what="the card's gamelists and collections"):
        """Say (once) what was skipped on ES-DE, and why: what, and the ES-DE themes when sync puts them on this card."""
        if not warned:
            warned.append(esde_problem)
            themes = [m.LABEL for m in (esde_pixel, esde_zelda) if m.wanted(layout_name, store.saved_card(card))]
            items = list(dict.fromkeys([what] + themes))
            verb, them = ("was", "it") if len(items) == 1 else ("were", "them")
            listed = items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"
            ui.warn(f"{esde_problem}, so {listed} {verb} skipped; "
                    f"sync on the Steam Machine or Steam Deck to get {them}")
    scrapes = layout_name in scrape_plan.SCRAPE_LAYOUTS
    scraped = {}

    def build_plan(present, recheck=None):
        if not scraped:
            print("🖼️  Reading scraped data...")
            scraped["data"] = scrape_plan.load_scrape_data(chosen)
            # a guest card's own ROMs (the seed) get no scrapes: only the games added this sync do
            scraped["rels"] = {s["bucket"]: [k.split("/", 1)[1] for k in available(s)
                                             if k in listings[s["bucket"]] and k not in seed.get(s["bucket"], {})]
                               for s in chosen}
        if disc_folders:  # scrapes name a ROM by its storage path; a disc game is in its own folder on the card
            moved_to = {os.path.join(dest_of(s), k.split("/", 1)[1]): os.path.join(dest_of(s), downloads.rom_rel(k, folders=folders_of(s)))
                        for s in chosen for k in folders_of(s)}
            found = present

            def present(path):
                return found(moved_to.get(path, path))
        hidden = {}
        if layout_name in frontend.ESDE_LAYOUTS:  # ES-DE lists every disc beside its playlist, so hide the discs of games that have one
            for s in chosen:
                disc_set = {k for g in m3u.file_groups(available(s)).values() if g[0].lower().endswith(".m3u") for k in g[1:]}
                if discs := [r for r in scraped["rels"][s["bucket"]] if f"{s['bucket']}/{r}" in disc_set]:
                    hidden[s["bucket"]] = discs
            if conf_jobs:  # each game's .conf sits beside its zip, out of the game list
                for bucket, rels in dosbox_conf.hidden_confs(
                        conf_jobs, {s["bucket"]: dest_of(s) for s in chosen if s["bucket"] in dosbox_conf.PREFIXES}).items():
                    hidden.setdefault(bucket, []).extend(rels)
        plan = scrape_plan.build_scrape_plan(layout_name, chosen, scraped["data"], scraped["rels"], dest_of, es_dir, present, base,
                                             recheck=recheck, **({"hidden": hidden} if hidden else {}))
        if esde_problem and plan["gamelists"]:
            skipped()
            plan["gamelists"] = {}
        if guest:  # never overwrite a file on a friend's card, nor a gamelist entry
            plan["jobs"] = guests.new_files(plan["jobs"])
            plan["writes"] = [w for w in plan["writes"] if cardfs.size(w[0]) is None]
            plan["gamelists"] = guests.new_gamelist_entries(plan["gamelists"])
        return plan

    def deleted_media(paths):
        """Guest syncs: the media on the card of the seeded ROMs at paths, where this layout names them."""
        gone = defaultdict(list)
        for bucket, found in seed.items():
            gone[bucket] += [k.split("/", 1)[1] for k, path in found.items() if path in paths]
        those = [s for s in systems if gone.get(s["bucket"])]
        if not (scrapes and those):
            return []
        plan = scrape_plan.build_scrape_plan(layout_name, those, scrape_plan.load_scrape_data(those), gone, dest_of, es_dir,
                                             lambda path: True, base, all_media=True)
        return sorted({p for p in [j[1] for j in plan["jobs"]] + [w[0] for w in plan["writes"]] if cardfs.size(p) is not None})

    def deleted_gamelists(paths):
        """Guest syncs: {gamelist file: [(rom rel, card path)]} for the seeded ROMs at paths, where this layout lists them."""
        out = defaultdict(list)
        if esde_problem:
            return out
        for s in systems:
            gl = scrape_plan.gamelist_path(layout_name, s, es_dir, dest_of(s))
            if gl:
                out[gl] += [(scummvm_unpack.played(layout_name, k.split("/", 1)[1]) if unpacks(s) else k.split("/", 1)[1], p)
                            for k, p in seed.get(s["bucket"], {}).items() if p in paths]
        return {gl: roms for gl, roms in out.items() if roms}

    # computed before the ROMs go; removed after, only those no ROM left on the card still names
    gamelists_gone = deleted_gamelists(set(extras)) if guest else {}
    media_gone = deleted_media(set(extras) | set(kept_extras)) if guest else []

    # the media of every ROM that will be on the card, so the totals and the space check count it
    planned = build_plan(lambda path: True) if scrapes else None
    scrape_todo = planned["jobs"] if planned else []
    summary = [f"{icon} {label}: {ui.bold(str(len(todo)))} to download ({ui.human_size(total_bytes(todo))}), "
               f"{len(jobs) - len(todo)} already present"
               for icon, label, todo, jobs, always in (("💿", "ROMs", rom_todo, rom_jobs, True), ("🧠", "BIOS", bios_todo, bios_jobs, True),
                                                       ("🤖", "Android", apk_todo, apk_jobs, False), ("🖼️", "Bezels", bezel_todo, bezel_jobs, False), ("🖼️", "Overlays", overlay_todo, overlay_jobs, False), ("🎮", "Drivers", driver_todo, driver_jobs, False),
                                                       ("📥", "3DS installs", install_todo, install_jobs, False), ("💾", "3DS SD data", sd_todo, sd_jobs, False), ("💾", "PSP add-ons", psp_todo, psp_jobs, False),
                                                       ("🎨", "Themes", theme_todo, theme_jobs, False))
               if always or jobs]
    if unpack_todo:
        summary.append(f"🕹️  ScummVM: {ui.bold(str(len(unpack_todo)))} game(s) to unpack ({ui.human_size(unpack_bytes)}), "
                       f"{len(unpack_games_found) - len(unpack_todo)} already unpacked")
    print("\n" + "\n".join(summary))
    if planned:
        scrape_plan.describe_scrape_plan(planned)
    if extras:
        print(f"🗑️  Local files no longer in the selection: {ui.bold(str(len(extras)))}")
    if theme_plan and theme_plan["remove"]:
        print(f"🗑️  Themes to remove: {ui.bold(str(len(theme_plan['remove'])))}")
        ui.print_head(theme_plan["remove"], len(theme_plan["remove"]))
    list_kept(kept_extras, "local ROM(s) no longer in the selection")
    list_kept(kept_overlays, "old overlay(s)")
    if renames or card_moves:
        print(f"📦 Card files to rename or move instead of downloading: {ui.bold(str(len(renames) + len(card_moves)))}")
    todo_all = rom_todo + bios_todo + apk_todo + bezel_todo + overlay_todo + driver_todo + install_todo + sd_todo + psp_todo + theme_todo + scrape_todo
    size = saved.get("size")

    def space(free):
        """Show the card's free space; the "Not enough space" text when the downloads don't fit."""
        print(f"💾 Free on the card: {ui.human_size(free)}" + (f" ({size} card)" if size else ""))
        need = total_bytes(todo_all) + unpack_bytes
        return f"Not enough space: {ui.human_size(need)} to download, {ui.human_size(free)} free" if need > free else None

    def frontend_step(dry_run):
        """Write the card's collections as the frontend's custom collections (ES-DE, Knulli, ROCKNIX, EmuDeck's ES-DE)."""
        if layout_name not in frontend.FRONTEND_LAYOUTS and layout_name not in ("muos", "spruce"):
            return
        entry = store.saved_card(card)

        def names(field):
            """The card's list field as its text items (anything else stored there is ignored)."""
            values = entry.get(field)
            return [v for v in values if isinstance(v, str)] if isinstance(values, list) else []
        by_id = {c["id"]: c for c in colls.load_collections()}
        mode = store.collection_mode(entry)
        only_surprises = {g.get("bucket") for s in chosen for g in s["games"] if g.get("from") == surprise.LABEL}
        synced_keys = {k for s in chosen for k in available(s)} - only_surprises  # a surprise alone matches no collection
        listed_ids = names("collections")
        card_colls = [by_id[i] for i in listed_ids if i in by_id]
        if mode == "off":
            card_colls = []
        elif mode == "any":
            card_colls += [c for c in by_id.values() if c["id"] not in listed_ids
                           and any(g.get("bucket") in synced_keys for g in c["games"])]
        # Kids Mode's hidden games are never in a collection, even when still on the card (--no-delete, a declined delete)
        card_colls = [{**c, "games": [g for g in c["games"] if not kids.is_hidden(g.get("bucket"))]} for c in card_colls]
        surprises = [x for x in entry.get("surprises") or () if isinstance(x, dict)
                     and isinstance(x.get("system"), str) and isinstance(x.get("bucket"), str) and not kids.is_hidden(x["bucket"])]
        if surprise.enabled(entry) and surprises:  # as saved now: the card editor may have changed them
            card_colls.append({"name": surprise.COLLECTION, "games": surprises})  # its art is added below
        owned = names("frontend_collections")
        if not card_colls and not owned:
            return
        mount = muos_collections.mount(entry) if layout_name == "muos" else None
        if layout_name == "muos" and mount is None:
            ui.warn("muos_storage must be sd1 or sd2: collections skipped")
            return
        if esde_problem:
            skipped()
            return
        coming = {(s["bucket"], downloads.rom_rel(k, folders=folders_of(s))) for s in chosen
                  for k in available(s) if k in listings[s["bucket"]]} if dry_run else set()

        def on_card(s, rel):
            return (s["bucket"], rel) in coming or cardfs.exists(os.path.join(dest_of(s), rel))

        if layout_name == "muos":
            plan = muos_collections.plan(base, muos_collections.wanted(card_colls, systems, on_card, mount), owned, args.no_delete)
        elif layout_name == "spruce":
            in_roms = [s for s in systems if not portmaster.skip(s, layout_name)]
            plan = spruce_collections.plan(base, spruce_collections.wanted(card_colls, in_roms, on_card), owned, args.no_delete)
        else:
            wanted = frontend.wanted_collections(layout_name, card_colls, systems, on_card,
                                                 {k: d for s in systems for k, d in folders_of(s).items()})
            plan = frontend.plan_collections(layout_name, base, wanted, owned, args.no_delete)
        # ES-DE groups collections without theme art, so on its layouts only main menu ones keep theirs
        arts = {frontend.safe_name(c["name"]): c["art"] for c in card_colls
                if c.get("art") and (layout_name not in frontend.ESDE_LAYOUTS or c.get("esde_main"))}
        if surprise.COLLECTION in plan["enable"]:
            arts[surprise.COLLECTION] = themeart.SURPRISE_ART
        arts = {name: art for name, art in arts.items() if name in plan["enable"]}
        if not store.card_flag(entry, "theme"):  # no Art Book Next copy, no ES-DE theme and no custom art
            arts = {}
        if dry_run:
            if layout_name == "muos":
                muos_collections.describe(plan)
            elif layout_name == "spruce":
                spruce_collections.describe(plan)
            else:
                frontend.describe_collections(plan, layout_name)
            if layout_name == "spruce":
                if not plan["unreadable"]:
                    themeart.describe(layout_name, base, arts, {*owned, *plan["owned"]},
                                      keep=args.no_delete)
            elif arts or store.card_flag(entry, "theme"):  # with no art to add it still names the art that would go
                themeart.describe(layout_name, base, arts, keep=args.no_delete)
            list_kept(plan.get("kept", []), "retired collection(s) and their art")
            return
        for warning in plan["warnings"]:
            ui.warn(warning)
        if layout_name == "muos":
            muos_collections.apply(plan)
            listed = False
        elif layout_name == "spruce":
            spruce_collections.apply(plan)
            listed = False
        else:
            listed = frontend.apply_collections(plan, layout_name, base)
        if plan["owned"] != owned:
            store.update_card(card, frontend_collections=plan["owned"])
        if layout_name == "spruce":  # also removes the pictures of collections that lost their art
            art = not plan["unreadable"] and themeart.install(layout_name, base, arts, {*owned, *plan["owned"]},
                                                              keep=args.no_delete)
        else:  # with no art to add it still removes the art sync-roms wrote before
            art = (bool(arts) or store.card_flag(entry, "theme")) and themeart.install(layout_name, base, arts, keep=args.no_delete)
        list_kept(plan.get("kept", []), "retired collection(s) and their art")
        # EmuDeck's ES-DE is on this computer, not the card, so its writes leave the card as it was
        if clean_card and layout_name != "emudeck" and (plan["writes"] or plan["deletes"] or listed or art):
            clean._clean_root = base
        if plan["writes"]:
            count = (len({os.path.dirname(p) for p, _ in plan["writes"]}) if layout_name == "muos"
                     else len(plan["enable"]) if layout_name == "spruce" else len(plan["writes"]))
            print(ui.green(f"💖 Wrote {count} collection(s) for {layout['label']}"))
        if layout_name == "rocknix" and (plan["writes"] or plan["deletes"] or art):
            print(f"💖 Run {os.path.basename(rocknix_collections.SCRIPT)[:-3]} from Ports on the device to install them")

    def pixel_step(dry_run):
        """On esde and emudeck: install or update the Pixel and Zelda ES-DE themes (outside frontend_step, which stops
        early when the card has no collections)."""
        changed = [m.step(layout_name, base, store.saved_card(card), dry_run, esde_problem, skipped)
                   for m in (esde_pixel, esde_zelda)]
        if any(changed) and clean_card and layout_name != "emudeck":  # EmuDeck's ES-DE is on this computer
            clean._clean_root = base

    def esde_steps(dry_run):
        """pixel_step, then frontend_step, so a new card's ES-DE themes are installed when the collections' art is
        written; with esde_problem nothing is installed, so frontend_step goes first and its skip warning (given once)
        names the gamelists and collections."""
        for step in (frontend_step, pixel_step) if esde_problem else (pixel_step, frontend_step):
            step(dry_run)
        auto_step(dry_run)

    def auto_step(dry_run):
        """On esde and emudeck: turn on ES-DE's Favorites and Last Played and turn off All Games (CollectionSystemsAuto)."""
        if layout_name not in frontend.ESDE_LAYOUTS or esde_problem:  # the steps before already said it was skipped
            return
        path = frontend.settings_path(layout_name, base)
        old = cardfs.text(path)
        before = (frontend.get_string(old, "CollectionSystemsAuto") or "").split(",")
        missing = ", ".join(n for n in frontend.AUTO_COLLECTIONS if n not in before)
        hidden = ", ".join(n for n in frontend.HIDDEN_AUTO if n in before)
        if not missing and not hidden:
            return
        if dry_run:
            if missing:
                print(ui.dim(f"💖 would enable ES-DE's automatic collections in es_settings.xml: {missing}"))
            if hidden:
                print(ui.dim(f"💖 would disable ES-DE's automatic collections in es_settings.xml: {hidden}"))
            return
        if cardfs.write_text(path, frontend.enable_auto(old, layout_name)):
            if missing:
                print(ui.green(f"💖 Enabled ES-DE's automatic collections: {missing}"))
            if hidden:
                print(ui.green(f"💖 Disabled ES-DE's automatic collections: {hidden}"))
            if clean_card and layout_name != "emudeck":  # EmuDeck's ES-DE is on this computer
                clean._clean_root = base

    def spruce_emu_step(dry_run):
        """On a spruce card: hide the BIOS zips and DOS game configs in the ROM folders from PyUI's game list (Emu/<folder>/config.json)."""
        if layout_name != "spruce":
            return
        owned = store.saved_card(card).get("spruce_emu")
        wanted = spruce_emu.wanted(chosen, lambda s: bool(available(s)))
        if names := dosbox_conf.names(conf_jobs):  # DOS game configs sit beside their zips
            folder = next(s["folders"]["spruce"] for s in chosen if s["bucket"] == "dos")
            wanted[folder] = sorted({*wanted.get(folder, []), *names})
        plan = spruce_emu.plan(base, wanted, owned)
        if dry_run:
            spruce_emu.describe(plan)
            return
        for warning in plan["warnings"]:
            ui.warn(warning)
        spruce_emu.apply(plan)
        if plan["owned"] != (owned if isinstance(owned, dict) else {}):
            store.update_card(card, spruce_emu=plan["owned"])
        if plan["writes"]:
            print(ui.green(f"🎮 Updated {len(plan['writes'])} Spruce emulator config(s)"))
            if clean_card:
                clean._clean_root = base

    def prune_drivers(dry_run):
        """Remove the drivers an earlier sync copied that the card doesn't get now, saying which (kept with --no-delete)."""
        old = drivers.prune(card, drivers_dir, [os.path.basename(p) for _, p, _ in driver_jobs], dry_run, keep=args.no_delete)
        if args.no_delete:
            list_kept([os.path.join(drivers_dir, name) for name in old], "old driver(s)")
        else:
            for name in old:
                print(f"  {ui.red('would delete')} {os.path.join(drivers_dir, name)}" if dry_run else ui.green(f"🧹 Removed old driver {name}"))

    def overlay_folders():
        """Remove the folders in the card's overlay packs that the delete prompt emptied (kept with --no-delete). The
        failure count."""
        if not overlay_root or args.no_delete:
            return 0
        try:
            overlays.remove_empty(overlay_root, overlay_packs)
        except OSError as e:
            ui.failure(ui.red(f"  ❌ old overlay folders: {e}"))
            return 1
        return 0

    def unpack_games(todo, failures):
        """Unpack each ScummVM game's version onto the card, recording it in the card's scummvm field once it is all
        there. The failure count."""
        print(ui.bold(f"\n🕹️  ScummVM: unpacking {len(todo)} game(s)"))
        failed = 0
        for i, (key, entry, dest) in enumerate(todo, 1):
            prog = ui.dim(f"[{i}/{len(todo)}]")
            try:
                tag = inventory.tag(key)
                with scummvm_unpack.source(key) as path:
                    bad = scummvm_unpack.unpack(path, entry, layout_name, dest, os.path.splitext(key.split("/", 1)[1])[0], False)
                reason = f"{bad} file(s) not unpacked" if bad else None
            except s3.ERRORS as e:
                reason = str(e)
            if reason:
                failed += 1
                failures.append((key, reason))
                ui.failure(f"  {prog} ❌ {ui.red(key)}: {reason}")
                continue
            try:
                cardfs.flush()  # its file list and .scummvm file, before the card field says it is there
            except OSError as e:
                failed += 1
                failures.append((key, str(e)))
                ui.failure(f"  {prog} ❌ {ui.red(key)}: {e}")
                continue
            print(f"  {prog} ✅ {key}")
            recorded[key] = {"zip": tag, "version": entry["version"], "id": entry["id"]}
            store.update_card(card, scummvm=dict(recorded))
        return failed

    def prune_azahar(dry_run):
        """Remove the 3DS installs an earlier sync copied that the card doesn't get now, saying which (kept with --no-delete,
        and when storage couldn't be read fully: the card may still get them)."""
        current = [os.path.basename(p) for _, p, _ in install_jobs]
        if not installs_complete:
            azahar.prune(card, install_dir, current, dry_run, keep=True)
            print(ui.dim("📥 not removing old 3DS installs: storage's 3DS files couldn't all be read"))
            return
        old = azahar.prune(card, install_dir, current, dry_run, keep=args.no_delete)
        if args.no_delete:
            list_kept([os.path.join(install_dir, name) for name in old], "old 3DS install(s)")
        else:
            for name in old:
                print(f"  {ui.red('would delete')} {os.path.join(install_dir, name)}" if dry_run else ui.green(f"🧹 Removed old 3DS install {name}"))

    capacity = budget.card_capacity(saved) if surprise.enabled(saved) and not guest else None
    if capacity:
        used = budget.card_usage(cardedit.card_entry(card, (device, layout_name)), systems).bytes
        if used > capacity:
            ui.warn(f"{card}'s picks take {cardedit.size_text(used)} of its {saved['size']}: "
                    f"{cardedit.size_text(used - capacity)} over")

    if args.dry_run:
        print(ui.yellow("\n🧪 Dry run — nothing downloaded or deleted"))
        free = free_space(base) + sum(cardfs.size(p) or 0 for p in extras + samples)  # the real run deletes these first
        if theme_plan:
            free += spruce_themes.freed(base, theme_plan["remove"])
        plan_json = {
            "downloads": [{"kind": kind, "key": key, "path": path, "size": size or 0}
                          for kind, todo in (("rom", rom_todo), ("bios", bios_todo), ("android", apk_todo), ("bezel", bezel_todo), ("overlay", overlay_todo), ("driver", driver_todo),
                                          ("3ds_install", install_todo), ("3ds_sd", sd_todo), ("psp_addon", psp_todo),
                                          ("theme", theme_todo), ("scrape", scrape_todo))
                          for key, path, size in todo],
            "delete": list(extras) + samples, "kept": kept_extras + kept_overlays, "theme_remove": theme_plan["remove"] if theme_plan else [], "rename": [{"from": a, "to": b} for a, b in renames + [(p, j[1]) for p, j in card_moves]],
            "missing": {"roms": missing, "bios": [k for k in bios_keys if k not in bios_have]},
            "unpack": [{"key": key, "path": scummvm_where(key, dest, recorded)[0], "size": entry.get("size") or 0}
                       for key, entry, dest in unpack_todo],
            "free_space": free}
        for key, path, _ in todo_all:
            print(f"  {key} {ui.dim('→')} {path}")
        short = space(free) if todo_all or unpack_todo else None
        if short:
            ui.failure(ui.red(f"❌ {short}"))
        for path, new in renames:
            print(f"  {ui.yellow('would rename')} {path} {ui.dim('→')} {new}")
        for path, job in card_moves:
            print(f"  {ui.yellow('would move')} {path} {ui.dim('→')} {job[1]}")
        for path in extras + samples:
            print(f"  {ui.red('would delete')} {path}")
        if unpack_todo:
            print(f"🧪 Would unpack {len(unpack_todo)} ScummVM game(s) ({ui.human_size(unpack_bytes)})")
        if theme_plan:
            spruce_themes.remove(base, theme_plan["remove"], True)
            spruce_themes.clear_copies(base, spruce_themes.stale_copies(base, theme_todo), True)
            spruce_themes.select(card, base, True)
            theme_options.write(card, base, theme_plan["names"], True)
            spruce_screensaver.write(card, base, theme_plan["names"], device, True, keep=args.no_delete)
        if not guest:
            prune_drivers(True)
            prune_azahar(True)
            install_apps(True)
            stage_spruce(True)
        stale_count = blank_count = 0
        if scrapes:
            stale_files = media_gone if guest else scrape_plan.stale_media(layout_name, manifest['systems'], roms_dir, stale_es_dir, base)
            if args.no_delete:
                list_kept(stale_files, STALE_MEDIA)
            else:
                stale_count = len(stale_files)
                print(f"🧹 Media on the card for ROMs it doesn't have: {stale_count} file(s) to remove")
            stale_set = set(stale_files)  # a stale blank picture is already counted there
            # es_dir, not stale_es_dir (None only for gamelists EmuDeck's ES-DE doesn't serve): the media roots are on the card either way
            blank_files = [] if guest else [p for p in scrape_plan.blank_media(layout_name, manifest["systems"], scraped["data"], base, es_dir)
                                            if p not in stale_set]
            if args.no_delete:
                list_kept(blank_files, BLANK_MEDIA)
            elif blank_files:
                blank_count = len(blank_files)
                print(f"🧹 Blank pictures storage no longer has: {blank_count} file(s) to remove")
                for path in blank_files:
                    print(f"  {ui.red('would delete')} {path}")
        if not guest:
            esde_steps(True)
        spruce_emu_step(True)
        if not guest:
            spruce_fixes.run(layout_name, base, True)
            onion_surprise.write_list(card, layout_name, base, roms_dir, systems, True)
        plan_json["stale_media"] = stale_count
        plan_json["blank_media"] = blank_count
        plan_json["totals"] = {"files": len(todo_all), "bytes": total_bytes(todo_all), "delete": len(extras),
                               "unpack": len(unpack_todo), "unpack_bytes": unpack_bytes,
                               "stale_media": stale_count, "blank_media": blank_count, "missing": len(missing)}
        if args.json:
            ui.emit_json(plan_json)
        print(ui.bold(f"\n🧪 Would download {len(todo_all)} file(s) ({ui.human_size(total_bytes(todo_all))}), "
                      f"delete {len(extras)} local file(s) and {stale_count + blank_count} media file(s); {len(missing)} listed ROM(s) not in storage"))
        portmaster.summary(card, port_waiting)
        return 0

    move_failed = 0
    for path, new in renames:
        try:
            downloads.rename_on_card(path, new)
        except OSError as e:
            move_failed += 1
            ui.failure(ui.red(f"  ❌ {path}: {e}"))
    for path, job in card_moves:
        try:
            os.makedirs(os.path.dirname(job[1]), exist_ok=True)
            os.replace(path, job[1])
        except OSError as e:  # downloaded instead
            ui.failure(ui.red(f"  ❌ {path}: {e}"))
            (bios_todo if job in bios_moves else rom_todo).append(job)
            todo_all.append(job)
    if clean_card and (renames or card_moves):
        clean._clean_root = base

    remove_samples(samples)
    if extras:  # cleared first so the free space shown below is what the downloads really get
        delete_extras(extras)
    picked_unpacks = {u[0] for u in unpack_games_found}

    def gone(key):
        folder, id_file = scummvm_where(key, scummvm_dest, recorded)
        return not os.path.exists(id_file) and not os.path.exists(os.path.join(folder, scummvm_unpack.LIST))
    forget = [k for k in recorded if scummvm_dest and k not in picked_unpacks and gone(k)]
    if forget:  # the games the delete prompt removed
        recorded = {k: v for k, v in recorded.items() if k not in forget}
        store.update_card(card, scummvm=recorded)
    cardfs.clear()
    for gl, roms in gamelists_gone.items():  # the entries of the ROMs that really went
        guests.remove_gamelist_entries(gl, [r for r, p in roms if not os.path.exists(p)])

    # on spruce cards t picks this sync's themes; the removals wait for the answer, so a kept theme isn't copied again
    pick_themes = theme_plan is not None and not ui.ASSUME_YES and ui.has_terminal()
    while todo_all or unpack_todo or pick_themes:
        if todo_all or unpack_todo:
            short = space(free_space(base) + (spruce_themes.freed(base, theme_plan["remove"]) if theme_plan else 0))
            if short:
                if ui.ASSUME_YES or not ui.has_terminal():  # nobody to answer "Try anyway?"
                    ui.fail(short, 1)
                ui.failure(ui.red(f"❌ {short}"))
                if not ui.confirm("Try anyway?", default=False):
                    print(ui.yellow("👋 Cancelled."))
                    return 0
        asks = ([f"download {len(todo_all)} file(s) ({ui.human_size(total_bytes(todo_all))})"] if todo_all else []) + (
            [f"unpack {len(unpack_todo)} ScummVM game(s) ({ui.human_size(unpack_bytes)})"] if unpack_todo else [])
        asked = " and ".join(asks)
        question = f"⬇️  {asked[:1].upper()}{asked[1:]}?" if asks else "Nothing to download. Continue?"
        answer = ui.choose(question, "ynt", "y", "t: themes for this sync") if pick_themes else "y" if ui.confirm(question) else "n"
        if answer == "n":
            print(ui.yellow("👋 Cancelled."))
            return 0
        if answer == "y":
            break
        picked = spruce_themes.pick("🎨 Themes for this sync only", theme_names, locked=store.saved_card(card).get("spruce_theme"))
        if picked is not None:
            theme_names = picked
            theme_plan = spruce_themes.plan(card, base, theme_names, args.no_delete)
            theme_jobs = downloads.with_sizes(theme_plan["jobs"])
            theme_todo = spruce_themes.todo(theme_jobs)
        if picked is not None:
            todo_all = rom_todo + bios_todo + apk_todo + bezel_todo + overlay_todo + driver_todo + install_todo + sd_todo + psp_todo + theme_todo + scrape_todo
            print(f"🎨 Themes: {ui.bold(str(len(theme_todo)))} to download ({ui.human_size(total_bytes(theme_todo))}), "
                  f"{len(theme_jobs) - len(theme_todo)} already present"
                  + (f"; {len(theme_plan['remove'])} to remove" if theme_plan["remove"] else ""))
    present = [n for n in theme_plan["remove"] if os.path.isdir(os.path.join(base, "Themes", n))] if theme_plan else []
    removal_failed = spruce_themes.remove(base, theme_plan["remove"], False) if theme_plan else 0
    if theme_plan:
        removal_failed += spruce_themes.clear_copies(base, spruce_themes.stale_copies(base, theme_todo), False)
    themes_removed = any(not os.path.isdir(os.path.join(base, "Themes", n)) for n in present)
    if removal_failed:  # a folder that couldn't be removed stays recorded, so the next sync tries again
        theme_plan["installed"] = spruce_themes.sorted_names(
            [*theme_plan["installed"], *(n for n in theme_plan["remove"] if os.path.isdir(os.path.join(base, "Themes", n)))])
    cardfs.clear()

    if clean_card and (todo_all or unpack_todo):  # nothing downloaded means nothing to finalize
        clean._clean_root = base
    started = time.monotonic()
    failures = []
    disc_dirs = {os.path.normpath(dest_of(s)): disc_dir for s in chosen if available(s)} if disc_dir else None
    failed = splore_failed + move_failed + removal_failed + downloads.run_downloads(rom_todo, "ROMs", "💿", roms_dir, failures, disc_dirs) + downloads.run_downloads(bios_todo, "BIOS", "🧠", bios_dir, failures)
    if unpack_todo:
        failed += unpack_games(unpack_todo, failures)
        cardfs.clear()
    if apk_jobs:
        failed += downloads.run_downloads(apk_todo, "Android", "🤖", apk_dir, failures)
    if bezel_jobs:
        failed += downloads.run_downloads(bezel_todo, "Bezels", "🖼️", bezel_dir, failures)
    if overlay_jobs:
        failed += downloads.run_downloads(overlay_todo, "Overlays", "🖼️", overlay_root, failures)
    if driver_entries:
        failed += downloads.run_downloads(driver_todo, "Drivers", "🎮", drivers_dir, failures)
    if install_jobs:
        failed += downloads.run_downloads(install_todo, "3DS installs", "📥", install_dir, failures)
    if sd_jobs:
        failed += downloads.run_downloads(sd_todo, "3DS SD data", "💾", sd_dir, failures)
    if psp_jobs:
        failed += downloads.run_downloads(psp_todo, "PSP add-ons", "💾", psp_dir, failures)
    # also when the card gets no drivers now (another device or layout): the ones sync copied before go
    if not guest:
        prune_drivers(False)
        failed += overlay_folders()
        prune_azahar(False)
    pico8_wrote = []
    if not guest:
        failed += install_apps(False, pico8_wrote)
    if theme_todo:
        failed += downloads.run_downloads(theme_todo, "Themes", "🎨", base if theme_plan else os.path.join(base, themes_dir), failures)
    if theme_plan:
        if theme_plan["installed"] != (store.saved_card(card).get("spruce_themes_installed") or []):
            store.update_card(card, spruce_themes_installed=theme_plan["installed"])
        theme_selected = spruce_themes.select(card, base, False)
        options_written = theme_options.write(card, base, theme_plan["names"], False)
        screensavers = []
        failed += spruce_screensaver.write(card, base, theme_plan["names"], device, False, keep=args.no_delete, wrote=screensavers)
        if (theme_selected or options_written or themes_removed or screensavers) and clean_card:
            clean._clean_root = base
    prefixed = 0
    for s in chosen:
        if disc_dir and available(s):
            prefixed += m3u.prefix_playlists(dest_of(s), disc_dir, [p for _, p, _ in rom_todo if p.lower().endswith(".m3u")])
    cardfs.clear()

    psvita_wrote = []
    if layout_name in frontend.ESDE_LAYOUTS and not guest:  # ES-DE launches an installed Vita game through its .psvita file
        for path, error in vita.add_psvita_files({dest_of(s) for s in chosen if s["bucket"] == "psvita"}, psvita_wrote):
            failed += 1
            failures.append((os.path.relpath(path, roms_dir), error))
            ui.failure(ui.red(f"  ❌ {os.path.relpath(path, roms_dir)}: {error}"))
        cardfs.clear()
    if clean_card and (pico8_wrote or prefixed or psvita_wrote):
        clean._clean_root = base

    stale, blank = [], []
    if scrapes:
        plan = build_plan(cardfs.exists, {path for _, path, _ in planned["jobs"]})  # media found current then still are
        scrape_todo = plan["jobs"]
        scrape_failed, wrote = scrape_plan.apply_scrape_plan(plan, base, failures)
        failed += scrape_failed
        if clean_card and wrote:
            clean._clean_root = base
        cardfs.clear()
        if not guest:
            stale = scrape_plan.stale_media(layout_name, manifest["systems"], roms_dir, stale_es_dir, base)
            stale_set = set(stale)  # a stale blank picture goes (or stays) with those
            # es_dir, not stale_es_dir (None only for gamelists EmuDeck's ES-DE doesn't serve): the media roots are on the card either way
            blank = [p for p in scrape_plan.blank_media(layout_name, manifest["systems"], scraped["data"], base, es_dir) if p not in stale_set]
        elif media_gone and not args.no_delete:  # a picture another ROM on the card still names stays (a ROM kept at the prompt too)
            swept = set(scrape_plan.stale_media(layout_name, systems, roms_dir, stale_es_dir, base))
            stale = [p for p in media_gone if p in swept]
        else:
            stale = media_gone
    if args.no_delete:
        list_kept(stale, STALE_MEDIA)
    else:
        remove_stale_media(stale)
    if args.no_delete:
        list_kept(blank, BLANK_MEDIA)
    else:
        remove_stale_media(blank, BLANK_MEDIA)
    cardfs.clear()
    for folder in [] if args.no_delete or guest else scrape_plan.prune_empty_systems(layout_name, manifest["systems"], roms_dir):
        print(ui.green(f"🧹 Removed empty system folder {os.path.relpath(folder, base)}"))
    cardfs.clear()
    if not guest:
        esde_steps(False)
    spruce_emu_step(False)
    if not guest and spruce_fixes.run(layout_name, base, False) and clean_card:
        clean._clean_root = base
    if not guest and onion_surprise.write_list(card, layout_name, base, roms_dir, systems, False) and clean_card:
        clean._clean_root = base
    try:
        cardfs.flush()  # the frontend settings, before the card is reported done
    except OSError as e:
        failed += 1
        failures.append(("frontend settings", str(e)))
    if not guest:
        failed += stage_spruce(False)  # last: the 7z is large, and the card's other writes come first
        try:
            cardfs.flush()  # the settings it recorded, before the card is reported done
        except OSError as e:
            failed += 1
            failures.append(("card settings", str(e)))
    if failures:
        report_failures(failures)
    if not failed and not args.no_eject and usersettings.load_settings().get("eject", True) is not False:
        clean._eject_root = base  # after the card tidy, which still needs it mounted
    failed_keys = {k for k, _ in failures}
    got = [j for j in rom_todo + bios_todo + apk_todo + bezel_todo + overlay_todo + driver_todo + install_todo + sd_todo + psp_todo + theme_todo + scrape_todo if j[0] not in failed_keys]
    done = (f"downloaded {len(got)} file(s) ({ui.human_size(total_bytes(got))}) in {ui.eta(time.monotonic() - started)}"
            + (f"; {len(missing)} listed ROM(s) not in storage" if missing else ""))
    if failed:
        ui.failure(ui.red(f"\n⚠️  Done with {failed} failure(s): {done}"))
    else:
        print(ui.green(f"\n🎉 Done: {done}"))
    spruce_os.remind(spruce_staged)
    portmaster.summary(card, port_waiting)
    pico8.remind(layout_name, pico8_wrote)
    return 1 if failed else 0


free_space = downloads.free_space
