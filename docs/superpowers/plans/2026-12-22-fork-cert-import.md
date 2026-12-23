# Syncthing-Fork Certificate By Import: Design And Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** `config apply` gives Syncthing-Fork 2.2.0.2+ its `<host>.local` web UI certificate by patching Fork's own config export and having the user import it.

**Spec:** the Design section here.

## Design

**Why:** Fork 2.2.0.2 removed its Custom certificate screen (GHSA-7wg4-c788-mjqv). Only Settings > Import and Export > Import Configuration still replaces `https-cert.pem` and `https-key.pem`.

**The pin:** Fork reads the *first* certificate of `https-cert.pem` and requires every certificate its web UI serves to be signed by that certificate's key. A leaf-first chain from the local CA fails it, and Fork loses its own Syncthing. So the file is the local CA under the label `X509 CERTIFICATE`, then the leaf as `CERTIFICATE`: Android's parser (BoringSSL `PEM_read_bio_X509`) accepts the old label, and Go's `tls.LoadX509KeyPair` skips it, so only the leaf is served. This also means no CA install on the device and no restart of Fork.

**Export freshness:** importing replaces Fork's whole config and index with the zip's, so the zip must be an export made after this run's REST calls. An old one would undo folders and roll back the index.

**Approaches:** patch a fresh export (picked); wait for upstream's `customHttpsCert` branch (no trusted certificate meanwhile); a self-signed certificate per device (each needs trusting in every browser). Limit: that branch pins the first certificate to be the served leaf itself, so if it ships the order must change.

**Flow in `_cert_part`:**
1. Right already when Fork serves the leaf *and* the export's `https-cert.pem` is the wanted bundle. Served but another layout (the old leaf-first import): treated as not right, and a new leaf is made, so the import can be seen by the served certificate changing.
2. Wait for a new export (its `stat` differs from before) that is usable.
3. Replace the two entries, push it over the export, wait for the import until Fork serves the leaf.
4. A skipped wait warns and is reported skipped, never a failure. The patched zip stays in place.

## Global Constraints

- Runs on Python 3.12 to 3.15; no new dependencies; tests with `uv run python -m unittest`.
- Dry runs push nothing, make no certificate and wait for nothing.
- Never print a key, API key or password.
- The zip's other entries keep their bytes and names, `sharedpreferences.dat` and `index-v2/` included.
- Conventional Commits; match the surrounding style (long lines, one-line docstrings).

## Review Focus

- Export made before the REST calls: never patched or pushed.
- Enter pressed while Fork is still writing the zip: not accepted, asked again, no crash.
- Encrypted new export: said so, asked again.
- Upgrade from the old leaf-first layout with the right leaf served: still handled, not reported as already set.
- `--yes` or no terminal: nothing pushed, a warning.

## Task 1: Certificate by patched export

**Files:** modify `src/sync_roms/local_ca.py`, `src/sync_roms/android_syncthing.py`, `CLAUDE.md`, `wiki/Commands.md`; test `tests/test_local_ca.py`, `tests/test_android_syncthing.py`.

**Interfaces:**
- `local_ca.ensure_device_cert(host, renew=False)`: `renew` makes a new pair even when the saved one is good. Return value unchanged.
- `local_ca.fork_bundle(pem: bytes) -> bytes`: the CA certificate with both label lines `X509 CERTIFICATE`, then `pem`.
- `android_syncthing.read_export(data)`: unchanged. `_export` returns `(key, port, https_cert bytes or None)`; `_cert_part` takes that `https_cert`.
- `android_syncthing.patch_export(data: bytes, cert: bytes, key: bytes) -> bytes | str`: the zip with `https-cert.pem` and `https-key.pem` replaced (added when missing), or why it can't be used, as `read_export` words it. Requires `config.xml`, `key.pem` and `cert.pem`; reuse `read_export`'s checks.

- [ ] **Step 1: tests, failing first.** In `test_local_ca`: `fork_bundle` starts with `-----BEGIN X509 CERTIFICATE-----`, its first DER equals the CA, its only `CERTIFICATE` block is the leaf, the leaf verifies with the CA key; and `renew=True` changes the certificate while a plain call reuses it. In `test_android_syncthing`: `patch_export` keeps every other entry byte for byte (a directory entry and binary `sharedpreferences.dat` among them), has each https entry once, and returns a string for a truncated zip, an encrypted one and one lacking `key.pem`; plus every Review Focus line, the success path (pushed to `EXPORT` once, bundle and key inside), a skip at each wait, and the dry run. Rework the old `Download/`, force-stop and CA-install tests rather than keeping them.
- [ ] **Step 2: implement.** `_hand_over` becomes: note `stat -c "%Y %s"` of `EXPORT`; `android.wait_for("export Syncthing-Fork's settings again (Settings > Import and Export > Export Configuration, no backup password): importing an older export would undo newer settings", fresh)`; pull with `adb.pull` into a temporary folder; `patch_export`; `adb.push` to `EXPORT`; `android.wait_for("import them back right away (Settings > Import and Export > Import Configuration): this sets the web UI's certificate", served)`. `fresh` is false while the stat is unchanged, and warns with the reason when a new export can't be used. Drop the force-stop, `Download/` files and their removal.
- [ ] **Step 3: docs.** Update the `config apply` passages in `CLAUDE.md` and `wiki/Commands.md` that describe `Download/`, the CA install and the Custom certificate screen, with the limit above in `CLAUDE.md`.
- [ ] **Step 4:** run both test modules and `tests/test_wiki.py`; commit `fix(config): set syncthing-fork's certificate by importing a patched export`.
