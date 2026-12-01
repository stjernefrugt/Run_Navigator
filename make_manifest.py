#!/usr/bin/env python3
"""Write manifest.json for Run Navigator.

Run Navigator (run_navigator.html) can only discover figures on a web server if it is told which files
exist. This script lists all images, .json files and Markdown notes below a folder and writes <folder>/manifest.json.

Usage
    python make_manifest.py figures              # write figures/manifest.json once
    python make_manifest.py figures --watch 30   # rewrite every 30 s (only when something changed)

From Python (e.g. at the end of your plotting notebook):
    from make_manifest import write_manifest
    write_manifest("figures")
"""
import argparse
import json
import os
import sys
import time

EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".avif", ".json", ".md"}


def collect(folder):
    """Return a sorted list of {path, mtime, size} for viewer-relevant files below folder."""
    files = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            if name.startswith(".") or name == "manifest.json":
                continue
            if os.path.splitext(name)[1].lower() not in EXTENSIONS:
                continue
            full = os.path.join(root, name)
            try:
                st = os.stat(full)
            except OSError:
                continue  # file vanished while scanning
            rel = os.path.relpath(full, folder).replace(os.sep, "/")
            files.append({"path": rel, "mtime": round(st.st_mtime, 3), "size": st.st_size})
    return files


def write_manifest(folder, quiet=False):
    """Write folder/manifest.json; returns the number of files listed. Skips writing if nothing changed."""
    folder = os.path.abspath(folder)
    files = collect(folder)
    target = os.path.join(folder, "manifest.json")
    try:
        with open(target) as f:
            if json.load(f).get("files") == files:
                return len(files)
    except (OSError, ValueError, AttributeError):
        pass
    data = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "files": files}
    tmp = target + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, target)  # atomic: the viewer never reads a half-written file
    try:
        os.chmod(target, 0o644)  # web servers usually need the file to be world-readable
    except OSError:
        pass
    if not quiet:
        print(f"{time.strftime('%H:%M:%S')}  {target}: {len(files)} files")
    return len(files)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", default="figures", help="figure folder (default: figures)")
    ap.add_argument("--watch", type=float, metavar="SECONDS", help="keep running and refresh every SECONDS")
    args = ap.parse_args()
    if not os.path.isdir(args.folder):
        sys.exit(f"not a folder: {args.folder}")
    write_manifest(args.folder)
    while args.watch:
        time.sleep(args.watch)
        write_manifest(args.folder)


if __name__ == "__main__":
    main()
