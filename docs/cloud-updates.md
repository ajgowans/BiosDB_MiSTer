# Updating the BIOS DB from your phone

## Set up Codex Cloud once

1. On the web or in the desktop app, open **Settings → Codex Cloud → Environments → Create environment**. Connect GitHub, select `ajgowans/BiosDB_MiSTer` on `main`, and name the environment **MiSTer BIOS DB**. Keep access private (**Only me** where shown).
2. Use Python 3. The helper uses only the standard library. Under **Additional allowed domains**, allow `archive.org`, `github.com`, `api.github.com`, `raw.githubusercontent.com`, and the Archive.org mirrors used by the item. Current examples are `ia600903.us.archive.org` and `dn721208.ca.archive.org`. Add the exact hostname if Archive.org redirects to a new mirror. Also allow the source host you use for ZIP links, such as `cdn.discordapp.com` for Discord.
3. For uploads, add the **Network secret** `MISTER_IA_AUTH`, scoped only to `s3.us.archive.org`, with the full value `LOW <access-key>:<secret-key>` from your Internet Archive account. Enter it in the secret settings. The helper sends it as the HTTPS Authorization header through the Cloud proxy. Read-only inspection and verification do not need it.
4. Publish the environment. Start a fresh cloud task to check repository access and run `python3 scripts/bios_pack.py --help`. On the phone, open **Codex** and select **MiSTer BIOS DB**. See the [Codex Cloud environment guide](https://learn.chatgpt.com/docs/environments/cloud-environments) and [Internet Archive credential guide](https://archive.org/account/s3.php).

## Start an update

Give Codex a working HTTPS ZIP link and the exact MiSTer folder, for example:

> Add the BIOS pack at [ZIP link] for games/Example/. Follow AGENTS.md, verify the archive downloads, and open a PR for the CSV. Tell me when the Downloader build is live.

For an update, say which members to add and whether the original must be retained. A cloud task has its own filesystem. Use a fresh link for an expired Discord attachment or supply the ZIP through a file attachment if your task supports it.

## Commands Codex uses

```sh
# Print candidate CSV rows from a local ZIP; does not edit the CSV.
python3 scripts/bios_pack.py inspect Example.zip --folder games/Example

# Upload a new pack to the existing item, keeping the ZIP filename.
python3 scripts/bios_pack.py upload Example.zip --folder games/Example

# Verify the public files match the local ZIP's selected payloads.
python3 scripts/bios_pack.py verify Example.zip --folder games/Example

# After the PR is merged and GitHub Actions finishes, check both manifests.
python3 scripts/bios_pack.py verify Example.zip --folder games/Example --database
```

- The default selection is `boot*.rom` and `boot*.vhd`. Use repeatable `--member exact/path` options for specific files or additional firmware.
- To add files to an existing ZIP, download it, keep its filename and all original members, append the new files, and pass `--replace-current-md5 <current-public-zip-md5>` to `upload`. The helper checks that checksum and every existing member before sending a change. It requests Archive.org version history. If a ROM needs replacing with different bytes, resolve the conflict with the owner and agree on the filename before proceeding.
- Archive.org can accept an upload and queue publication. Use the [item history](https://archive.org/history/mister_bios_db) and repeat the read-only `verify` check until the files work. A timeout or uncertain response warrants checking the existing job and URL before another write.
- Edit `external_files.csv` with only the intended rows. For a pack expansion, verify all members but use `--member` for the new entries when preparing the CSV. Open a PR and merge it after review. A push to `main` runs [Build Custom Database](https://github.com/ajgowans/BiosDB_MiSTer/actions/workflows/build_db.yml) and publishes the `db` branch. Check the run and then verify the live [JSON](https://raw.githubusercontent.com/ajgowans/BiosDB_MiSTer/db/bios_db.json) and [Downloader ZIP](https://raw.githubusercontent.com/ajgowans/BiosDB_MiSTer/db/db.json.zip). Report the archive, PR or commit, and build links.
