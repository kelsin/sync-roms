## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `AccessDenied` / `Unable to locate credentials` | Define the `roms-readonly` profile in `~/.aws/config` and `~/.aws/credentials`; `sync-roms doctor` checks the profile, storage and tools |
| `cards.json isn't valid JSON` (or another data file) | Fix the file (the last good copy of `cards.json` is `cards.json.bak`); sync-roms never overwrites a file it can't parse. `sync-roms check` lists the problems |
| "listed but not in storage" warnings | A game on your card (or a required BIOS file) isn't in storage; it is skipped |
| `<card> has no games picked` or `<card> has nothing to sync` | Your card has no games picked, or none of them are in storage. Add games with `sync-roms edit` |

## Transfer speed (AWS CLI only)

These `s3` settings are read by the `aws s3 cp`/`sync` commands, not by `sync-roms` itself (which uses boto3 and its own worker pool). Set them if you also move files with the AWS CLI. The defaults are 10 concurrent requests and 8MB multipart chunks. `upload` and `scrape` size their own parallelism from your CPU cores and don't need them.

```bash
for p in roms-readonly roms; do
  aws configure set s3.max_concurrent_requests 32 --profile $p
  aws configure set s3.max_queue_size 2000 --profile $p
  aws configure set s3.multipart_threshold 64MB --profile $p
  aws configure set s3.multipart_chunksize 32MB --profile $p
done
```

The threshold and chunk size apply in both directions: large files move as parallel 32MB ranges on download and 32MB parts on upload. Concurrency is the setting that matters most for many small files. Lower it if your router or uplink starts timing out.
