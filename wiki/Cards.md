## Cards (`cards`)

A card is a folder name (the card root's name) with a remembered device, layout and games.

- `cards list` (or just `cards`) shows the space each card's picks take (ROMs, scrapes and BIOS) against its size, how many full systems and games it syncs, and which of Surprise (🎁), theme art (🎨), collections (💖), RetroAchievements (🎖️) and RAOfflineProxy (🏆) are on, whether it is a Kids Mode card (🧒; adult-tagged games are left out of its counts and sizes), and on a spruce, Android or EmuDeck card whether Syncthing (🔄) is. Guest cards (a friend's card, marked 👤) are hidden unless you pass `--all`.
- `cards new NAME --device ID|full --layout NAME [--size SIZE]` creates a card; `cards set NAME` changes one's device, layout or size.
- `cards rename OLD NEW` and `cards delete NAME` rename and delete one.
- `cards layout [CARD] --layout NAME` moves the mounted card's ROMs, BIOS and RetroArch saves and states to another layout's folders and saves the layout (the device stays). `--dry-run` previews, `--yes` skips the question. A progress bar counts the moves and deletions. A folder the old layout shares between systems (Onion's `NGP`, say) is split by which system's storage folder holds each ROM (the first system's when none does). Files already at a destination are left; the rest is for a sync to fill in. A change to or from `muos` leaves saves and states where they are and lists them, since muOS uses Pickles' own, not RetroArch's. The old layout's scraped media (gamelists and media folders) is deleted from the old ROM folders; the new layout's own is installed by the next sync.
- `cards install [CARD]` puts storage's newest `os/spruceos/spruceV<version>.7z` on a `spruce` card, for a new setup (for example after `cards layout --layout spruce`; run a sync after). It runs only on a mounted SD card's root, never on another folder named after the card. It downloads the release to a temporary folder and tests it, lists what is kept and what is deleted, and asks first (the answer defaults to yes). It is a clean install: everything at the card root is deleted except `Roms/` and the system folders macOS and Windows keep there (BIOS, saves, themes and the rest go; a sync afterwards puts BIOS, themes and the rest back); the release is then unpacked without replacing files already on the card. The download and the unpacking each show a progress bar (the download with its speed and time left). `--dry-run` downloads, deletes and writes nothing, `--yes` skips the question (without a terminal it is required, or the command exits 2). Only `spruce` cards for now. Needs the 7z (`sync-roms install`); a sync then doesn't stage that 7z again. A sync of a mounted `spruce` card missing `spruce/`, `App/` or `Emu/` offers this install first (with a terminal and without `--yes`).
- `cards clean [CARD]` deletes such media that other layouts left on a card (`--dry-run` previews).
- For `cards layout`, `cards install` and `cards clean`, CARD is a saved card's name or its mounted folder (default: the current directory). A card's name is looked up as a mounted volume: `/Volumes/<name>` on macOS, the drive whose volume label is the name on Windows (more than one match asks for the folder instead), and `/media/$USER/<name>`, `/run/media/$USER/<name>` or `/mnt/<name>` on Linux.
- `cards copy SRC DST` merges games, excluded and collections (not surprises) into DST, skipping systems it can't play.
- `cards export FILE` writes the cards you pick to a file, flattening surprises and collections into games; it asks before overwriting an existing FILE (default yes; `--yes` overwrites, and without a terminal it exits 2 unless `--yes`). `cards import FILE` adds the ones you pick from such a file, keeping size, device, layout, games and excluded and turning Surprise off (`r` renames a card, `p` prefixes all).

### `cards.json`

```json
{ "RGSP": { "device": "anbernic-rg-sp", "layout": "nextui", "games": { "gb": { "full_system": true }, "gba": [ { "title": "Game", "bucket": "gba/Game.zip" } ] } } }
```

| Field | Holds |
| --- | --- |
| `device`, `layout` | the device id (or `full`) and the layout |
| `size` | the card's size, from `--size` |
| `games` | system ids mapped to the games picked there, a multi-disc game with one entry per file |
| a system in `games` set to `{"full_system": true}` | sync every file in the system's storage folder (subfolders included) instead of a list, so adding a file to storage is enough to publish it. No system is one by default. Toggled by `f` in the card editor (🗂️) or `games full SYSTEM on\|off`; the list the system had stays in the entry as `games` and comes back when it is switched off |
| `excluded` | `{"gba": ["gba/A.zip"]}`: collection games (and direct picks) this card opts out of, by switching them off (and back on) in a system's game list, where they show as 📦 or 💖 |
| `collections` | ids of your collections on this card; their games can be switched off one by one in a system's game list (into `excluded`). Single games picked from a collection with `l` → `Enter` are ordinary picks in `games` |
| `systems_off` | system ids turned off on this card with `x` in the card editor: nothing syncs for them and Surprise skips them, while their picks and collections stay saved. Absent when none |
| `surprise` | Surprise on or off, only when it differs from the layout's default |
| `surprises` | the current surprises, `[{"system", "bucket", "title", "files"?}]`, `files` being a multi-disc game's other keys |
| `surprise_excluded_systems` | system ids Surprise never picks from on this card, on top of the setting of the same name |
| `surprise_tags` | tag ids Surprise picks only from on this card (a game with any of them); overrides the setting of the same name. Absent when none |
| `theme` | `false` (like `raofflineproxy`, on when absent and switched in the card editor's `S` menu): a sync doesn't copy Art Book Next, doesn't select it in ES-DE or Knulli, doesn't install the Pixel theme in ES-DE and adds no collection art (Surprise's included) |
| `collection_mode` | A collection is written when it is chosen for the card or any of its games is on it (absent). `chosen`: only the chosen ones. `off`: none, and a sync removes the ones it wrote before; the games themselves still sync. Surprise's collection and Onion's Surprise app follow only Surprise. An old `custom_collections: false` reads as `off` |
| `raofflineproxy` | `false`: no RAOfflineProxy on the card |
| `retroachievements` | `false` (on when absent, switched in the card editor's `S` menu): clears the RetroAchievements login and turns achievements off on the card, whatever the `ra_*` settings say, even a login typed on the device: on every sync and `config apply` for spruce cards (its RetroAchievements settings, `Saves/cheevos/apikey.txt` and RetroArch's configs) and Knulli cards (`knulli.conf`), and on `config apply` only for Android (RetroArch, PPSSPP, Flycast, Dolphin, ARMSX2) and EmuDeck (RetroArch) cards; other layouts are left alone. Keys a standalone emulator's, spruce's or Knulli's file doesn't have are not added. RAOfflineProxy is off with it |
| `syncthing` | `false` (stored only when it differs from the device's default, switched in the card editor's `S` menu on spruce, Android and EmuDeck cards): sync and `config apply` skip every Syncthing step for the card and remove nothing from the device. The `syncthing` setting off still wins |
| `kids_mode` | `true` on a Kids Mode card: games tagged `adult` (and their discs) are hidden from the card's editor and sync, and a sync deletes them from the card (`--no-delete` keeps them); picks stay saved. A guest card only hides them. Switched in the card editor's `S` menu. Absent when off |
| `muos_storage` | `muos` cards: `"sd1"` (default, mounted at `/mnt/mmc`) or `"sd2"` (`/mnt/sdcard`), the storage muOS reads the ROMs from, which collection entries point at. Set it by hand; there is no editor for it |
| `spruce_theme` | `spruce` cards: the current PyUI theme (a folder name from storage's `os/spruceos/themes/`), picked in the card editor's `S` menu; synced when storage has it and set as the card's selected theme |
| `spruce_themes_installed` | written by sync: the theme folders it installed on a `spruce` card, the only ones it removes when they are no longer synced |
| `spruce_os_kept` | written by sync: the spruceOS 7z files `--no-delete` kept at a `spruce` card's root, which the next sync without it removes |
| `frontend_collections`, `drivers`, `azahar_installs`, `pico8`, `surprise_app`, `raofflineproxy_app`, `quests_app`, `spruce_os`, `spruce_emu` | written by sync: the collections, driver zips, 3DS update and DLC CIAs, PICO-8 zip, Surprise app, RAOfflineProxy file, Quests app and spruceOS file it put on the card, so each is copied once and only sync's own files are replaced or removed |

## Guest cards (`--guest`)

For a card that isn't yours (a friend's), run `sync-roms sync CARD --guest` once: the card is remembered as a guest card, and `F` in the [card editor](Editing-games#editing-a-cards-games-edit-games) turns that off. A guest sync only adds ROMs, their BIOS and their [scraped data](Syncing-a-card#scraped-data-on-the-card), and leaves the rest of the card alone (no other ROMs or media are deleted or overwritten): no Surprise, apps, themes, collections, drivers, settings or fixes.

- Each sync starts from what the card already holds: every ROM in storage whose file is on the card (same name, ignoring case and Unicode form, and same size) becomes a pick. The editor opens on those picks; add games to copy them.
- A file already on the card is never overwritten, and a gamelist only gains entries for ROMs it doesn't list (one that can't be read is left as it is, with a warning).
- Only the ROMs found on the card at the start that you deselect in the editor are deleted (after you confirm, unless `--no-delete`), with their scraped media. A system turned off with `x` is skipped entirely. Your friend's other files are never deleted or overwritten. The exceptions: on Spruce cards, BIOS zips sync puts in a ROM folder are added to that system's `Emu/<folder>/config.json` ignore list, and the usual end-of-run tidy runs. Loose discs are left where they are.
- Without the editor (`--yes`, `--json`, no terminal) the picks are what the card holds and nothing is deleted.
- `F` in the editor asks before making a card a guest card, since its picks are replaced by the ROMs found on the card (answer No or Esc to leave it alone); turning guest off asks nothing.
- Turning guest off in the editor during a sync takes effect on the next sync.
