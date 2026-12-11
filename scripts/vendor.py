"""Fetch the front end's npm packages WITHOUT npm.

For each runtime package in package-lock.json: download the exact `resolved` tarball, verify it
against the lockfile's `integrity` (sha512) and unpack it to vendor/<name>/ (the tarball's
package/ directory). No install scripts exist to run: nothing in the tarball is executed.
Tarballs are cached in ~/.cache/hexregius-vendor/.

python3 -I scripts/vendor.py          # (re)creates vendor/
"""
import base64
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(os.path.expanduser("~"), ".cache", "hexregius-vendor")
VENDOR = os.path.join(ROOT, "vendor")
# Runtime packages the front end imports (the updater plugin is dropped in this fork).
PACKAGES = ["@tauri-apps/api", "@tauri-apps/plugin-dialog", "lucide", "split.js", "three"]


def fetch(url, integrity):
    algo, want = integrity.split("-", 1)
    if algo != "sha512":
        sys.exit(f"unsupported integrity {algo} for {url}")
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, url.rsplit("/", 1)[1])
    data = open(path, "rb").read() if os.path.exists(path) else None
    if data is None:
        if not url.startswith("https://registry.npmjs.org/"):
            sys.exit(f"refusing non-registry URL {url}")
        with urllib.request.urlopen(url, timeout=60) as r:
            data = r.read()
    got = base64.b64encode(hashlib.sha512(data).digest()).decode()
    if got != want:
        sys.exit(f"INTEGRITY MISMATCH for {url}\n  lockfile {want}\n  got      {got}")
    with open(path, "wb") as f:
        f.write(data)
    return data


def safe_extract(data, dest):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        for m in tf.getmembers():
            if not (m.isfile() or m.isdir()):
                continue  # no links, devices
            name = m.name.split("/", 1)[1] if "/" in m.name else ""
            if not name or name.startswith("/") or ".." in name.split("/"):
                continue
            out = os.path.join(dest, name)
            if m.isdir():
                os.makedirs(out, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with tf.extractfile(m) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)


def main():
    lock = json.load(open(os.path.join(ROOT, "package-lock.json"), encoding="utf-8"))["packages"]
    shutil.rmtree(VENDOR, ignore_errors=True)
    manifest = {}
    for name in PACKAGES:
        e = lock["node_modules/" + name]
        data = fetch(e["resolved"], e["integrity"])
        safe_extract(data, os.path.join(VENDOR, name))
        manifest[name] = {"version": e["version"], "integrity": e["integrity"]}
        print(f"{name}@{e['version']}  ok")
    with open(os.path.join(VENDOR, "MANIFEST.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)


if __name__ == "__main__":
    main()
