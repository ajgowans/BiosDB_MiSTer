#!/usr/bin/env python3
"""Inspect, upload, and verify ROM ZIPs for the MiSTer BIOS DB."""

import argparse
import csv
from hashlib import md5, sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from zipfile import BadZipFile, ZipFile

ITEM = "mister_bios_db"
DOWNLOADS = f"https://archive.org/download/{ITEM}"
CATALOG = f"https://archive.org/metadata/{ITEM}"
UPLOADS = f"https://s3.us.archive.org/{ITEM}"
DATABASE = "https://raw.githubusercontent.com/ajgowans/BiosDB_MiSTer/db"
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
BOOT_FILE = re.compile(r"boot[0-9]*\.(?:rom|vhd)", re.IGNORECASE)


def read_url(url):
    request = Request(url, headers={"Cache-Control": "no-cache"})
    with urlopen(request, timeout=30) as response:
        return response.read()


def pack_index(archive):
    members = {}
    for info in archive.infolist():
        path = PurePosixPath(info.filename)
        if path.is_absolute() or ".." in path.parts or "\\" in info.filename:
            raise ValueError(f"Unsafe ZIP member: {info.filename!r}")
        if info.filename in members:
            raise ValueError(f"Duplicate ZIP member: {info.filename!r}")
        members[info.filename] = info
    return members


def describe(data, zip_name, folder, chosen):
    with ZipFile(BytesIO(data)) as archive:
        members = pack_index(archive)
        if chosen is None:
            chosen = sorted(name for name, info in members.items()
                            if not info.is_dir()
                            and not name.startswith("__MACOSX/")
                            and BOOT_FILE.fullmatch(PurePosixPath(name).name))
        if not chosen:
            raise ValueError("No boot files found. Use --member for other firmware.")
        rows, installs = [], set()
        for name in chosen:
            filename = PurePosixPath(name).name
            if name not in members or members[name].is_dir() or not SAFE_NAME.fullmatch(filename):
                raise ValueError(f"Missing or unsupported ZIP member: {name!r}")
            path = f"{folder}/{filename}"
            if path.casefold() in installs:
                raise ValueError(f"Duplicate install path: {path}")
            installs.add(path.casefold())
            payload = archive.read(name)
            if not payload or payload[:4096].lstrip().lower().startswith((b"<html", b"<!doctype html")):
                raise ValueError(f"Empty or HTML payload: {name}")
            rows.append((path, f"{DOWNLOADS}/{zip_name}/{quote(name, safe='')}",
                         len(payload), md5(payload).hexdigest(), sha256(payload).hexdigest()))
        return rows


class NoUploadRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, msg, headers, newurl):
        return None


def upload(data, name, replaces):
    catalog = json.loads(read_url(CATALOG))
    if catalog.get("metadata", {}).get("identifier") != ITEM:
        raise ValueError("Unable to confirm the destination archive item.")
    matching = [f for f in catalog["files"] if f["name"].casefold() == name.casefold()]
    if matching:
        if len(matching) != 1 or matching[0]["name"] != name:
            raise ValueError("Archive ZIP name already exists with ambiguous casing.")
        prior = matching[0].get("md5")
        if prior == md5(data).hexdigest():
            print("Identical ZIP is already cataloged.")
            return
        if not prior or replaces != prior:
            raise ValueError(f"Archive ZIP already exists (MD5 {prior}). Review it before replacing.")
        original = read_url(f"{DOWNLOADS}/{name}")
        if md5(original).hexdigest() != prior:
            raise ValueError("Public ZIP differs from catalog checksum; retry the read later.")
        with ZipFile(BytesIO(original)) as old, ZipFile(BytesIO(data)) as new:
            pack_index(old)
            new_index = pack_index(new)
            for member in old.namelist():
                if member not in new_index or old.read(member) != new.read(member):
                    raise ValueError(f"Replacement omits or changes an existing member: {member}")
    elif replaces:
        raise ValueError("The expected prior ZIP is absent.")

    secret = os.environ.get("MISTER_IA_AUTH")
    if not secret:
        raise ValueError("Configure the MISTER_IA_AUTH network secret before uploading.")
    request = Request(f"{UPLOADS}/{name}", data=data, method="PUT", headers={
        "Authorization": secret,
        "Content-Type": "application/zip",
        "Content-MD5": md5(data).hexdigest(),
        "X-Archive-Queue-Derive": "0",
        "X-Archive-Keep-Old-Version": "1",
    })
    try:
        with build_opener(NoUploadRedirect()).open(request, timeout=120) as response:
            if not 200 <= response.status < 300:
                raise ValueError(f"Upload returned HTTP {response.status}.")
    except (HTTPError, URLError, TimeoutError) as error:
        status = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
        raise ValueError(f"Upload outcome needs checking ({status}); check the item before retrying.") from None
    print("Upload accepted. Run verify once Archive.org has processed it.")


def verify(rows, database):
    for path, url, size, digest, strong_digest in rows:
        data = read_url(url)
        if (len(data), md5(data).hexdigest(), sha256(data).hexdigest()) != (size, digest, strong_digest):
            raise ValueError(f"Public ROM content differs: {path}")
        print(f"Archive verified: {path}")
    if database:
        manifest = read_url(f"{DATABASE}/bios_db.json")
        with ZipFile(BytesIO(read_url(f"{DATABASE}/db.json.zip"))) as bundle:
            check_manifest(manifest, rows, "bios_db.json")
            check_manifest(bundle.read("db.json"), rows, "db.json.zip")


def check_manifest(manifest, rows, label):
    files = json.loads(manifest)["files"]
    for path, url, size, digest, _ in rows:
        record = files.get(path, {})
        actual = (record.get("url"), record.get("size"), record.get("hash"), record.get("overwrite"))
        if actual != (url, size, digest, False):
            raise ValueError(f"Published {label} is missing the expected record: {path}")
        print(f"{label} verified: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    for operation in ("inspect", "upload", "verify"):
        command = sub.add_parser(operation)
        command.add_argument("zip", type=Path)
        command.add_argument("--folder", required=True, help="Exact install path, e.g. games/Example")
        command.add_argument("--member", action="append", help="Exact ZIP member, repeatable")
        if operation == "upload":
            command.add_argument("--replace-current-md5", help="Required to extend an existing published ZIP")
        if operation == "verify":
            command.add_argument("--database", action="store_true", help="Also check both published manifests")
    args = parser.parse_args()
    name = args.zip.name
    if not SAFE_NAME.fullmatch(name) or not name.endswith(".zip"):
        parser.error("Expected a named .zip using letters, digits, dots, underscores or hyphens.")
    if not args.folder.startswith("games/") or not SAFE_NAME.fullmatch(args.folder[6:]):
        parser.error("--folder must be games/<exact core name>.")
    try:
        data = args.zip.read_bytes()
        rows = describe(data, name, args.folder, args.member)
        if args.operation == "inspect":
            csv.writer(sys.stdout, lineterminator="\n").writerows(
                (path, url, size, digest, "bios", "overwrite:false", "")
                for path, url, size, digest, _ in rows
            )
        elif args.operation == "upload":
            with ZipFile(BytesIO(data)) as archive:
                if archive.testzip() is not None:
                    raise ValueError("ZIP failed its integrity check.")
            upload(data, name, args.replace_current_md5)
        else:
            verify(rows, args.database)
    except (OSError, ValueError, RuntimeError, BadZipFile, NotImplementedError, KeyError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
