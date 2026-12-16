## First run

The first run asks where storage is and saves the answer in `settings.json` in the [data folder](Commands#data-folder):

- **A bucket name** is saved as `bucket`. It then asks for an optional custom S3 endpoint URL (blank for AWS), saved as `endpoint`, for S3-compatible storage such as MinIO or Cloudflare R2 (requests then use path-style addressing).
- **An absolute folder path** (a mounted network share, `/Volumes/roms`, or `~/roms`) is saved as `root` and replaces the bucket and AWS entirely, with the same layout (`<system>/…`, `BIOS/…`, `scrapes/…`). An answer with a `/` (other than `s3://…`) or naming an existing folder is a folder, never a bucket name.
- **With no terminal to ask on**, set `ROMS_BUCKET` or `ROMS_ROOT` (or pass `--bucket` or `--root`).

The device setup guide (`sync-roms guide` opens it in a browser) lists the steps to finish a device by hand once its card is synced: apps to install and the frontend, RetroArch and emulator settings to change, for the device and layout you pick (or a card, which sets both and lists only the RetroArch cores for the systems it has games for; Spruce is the first and default layout of a device that doesn't run Android).
