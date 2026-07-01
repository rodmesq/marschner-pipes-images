#!/usr/bin/env python3
"""
Copy the canonical pipe photos into this repo, then emit image_urls.json.

Source: Cachimbos Vovo project — numeric folders 1..112 containing
  files named `Pipe N_K.jpeg` (case-insensitive, .jpg accepted too).

Skipped:
  - Non-numeric folders (.claude, .env, etc.) and non-directories
  - Hidden files (dotfiles) inside pipe folders
  - iCloud sync duplicates: filenames matching ` \\d+\\.jpeg$`
    e.g. `Pipe 6_2 2.jpeg` — the canonical is `Pipe 6_2.jpeg`
  - Files that don't match the `Pipe N_K.jp(e)g` pattern
  - Files whose N in the filename disagrees with the folder number

Output:
  pipes/<N>/Pipe N_K.jpeg      — verbatim copies, sorted by K (numeric)
  image_urls.json              — { "N": [raw.githubusercontent URLs] }
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

SRC_ROOT = Path(
    "/Users/rod/Library/CloudStorage/OneDrive-Personal/Rodrigo/Vida Luxembourg/2026/Cachimbos Vovo",
)
REPO_ROOT = Path.home() / "Projects" / "marschner-pipes-images"
DST_ROOT = REPO_ROOT / "pipes"
MANIFEST_PATH = REPO_ROOT / "image_urls.json"

RAW_URL_BASE = (
    "https://raw.githubusercontent.com/rodmesq/marschner-pipes-images/main/pipes"
)

PIPE_FILE_RE = re.compile(r"^Pipe\s+(\d+)_(\d+)\.jpe?g$", re.IGNORECASE)
ICLOUD_DUP_RE = re.compile(r" \d+\.jpe?g$", re.IGNORECASE)


def _cp_with_retry(src: Path, dst: Path, retries: int = 3) -> None:
    """Shell out to /bin/cp with retries. macOS cp hydrates OneDrive stubs."""
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            subprocess.run(
                ["/bin/cp", "-p", str(src), str(dst)],
                check=True,
                timeout=600,  # 10 min per file — generous for OneDrive downloads
            )
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            last_err = e
            if dst.exists():
                dst.unlink(missing_ok=True)
            sleep_s = 2 ** attempt
            print(f"    retry {attempt + 1}/{retries} for {src.name} (sleep {sleep_s}s)…")
            time.sleep(sleep_s)
    raise RuntimeError(f"cp failed after {retries} retries: {src} — {last_err}")


def collect_photos(pipe_folder: Path, expected_num: int) -> list[tuple[int, Path]]:
    photos: list[tuple[int, Path]] = []
    for f in pipe_folder.iterdir():
        if not f.is_file():
            continue
        if f.name.startswith("."):
            continue
        if ICLOUD_DUP_RE.search(f.name):
            continue
        m = PIPE_FILE_RE.match(f.name)
        if not m:
            continue
        if int(m.group(1)) != expected_num:
            continue
        photos.append((int(m.group(2)), f))
    photos.sort(key=lambda t: t[0])
    return photos


def main() -> int:
    if not SRC_ROOT.is_dir():
        sys.exit(f"Source not found: {SRC_ROOT}")
    DST_ROOT.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, list[str]] = {}
    folders_found = 0
    total_copied = 0
    empty_folders: list[int] = []
    skipped_non_numeric: list[str] = []

    for entry in sorted(SRC_ROOT.iterdir()):
        if not entry.is_dir():
            continue
        if not entry.name.isdigit():
            skipped_non_numeric.append(entry.name)
            continue
        n = int(entry.name)
        if n < 1 or n > 112:
            skipped_non_numeric.append(entry.name)
            continue

        folders_found += 1
        photos = collect_photos(entry, n)
        if not photos:
            empty_folders.append(n)
            continue

        dst_dir = DST_ROOT / str(n)
        dst_dir.mkdir(parents=True, exist_ok=True)
        urls: list[str] = []
        already_present = 0
        copied_now = 0
        for _, src_file in photos:
            dst_file = dst_dir / src_file.name
            src_size = src_file.stat().st_size
            # Idempotent: skip if a valid (non-zero, correct-size) copy exists.
            if dst_file.exists() and dst_file.stat().st_size == src_size and src_size > 0:
                already_present += 1
            else:
                # Prefer /bin/cp — macOS's cp waits for OneDrive Files-On-Demand
                # to hydrate the stub, whereas shutil.copy2 uses fcopyfile which
                # bails with ETIMEDOUT (errno 60) on cold stubs.
                if dst_file.exists():
                    dst_file.unlink()
                _cp_with_retry(src_file, dst_file)
                copied_now += 1
            encoded = urllib.parse.quote(src_file.name)
            urls.append(f"{RAW_URL_BASE}/{n}/{encoded}")
        manifest[str(n)] = urls
        total_copied += copied_now
        marker = "" if copied_now else "  (resumed)"
        print(
            f"pipe #{n:>3}: {len(photos)} photos"
            f"  (+{copied_now} new, {already_present} already present){marker}",
        )

    # Sort manifest keys numerically for stable output
    ordered = {str(k): manifest[str(k)] for k in sorted(int(k) for k in manifest)}
    MANIFEST_PATH.write_text(json.dumps(ordered, indent=2, ensure_ascii=False) + "\n")

    print()
    print("=" * 60)
    print(f"Pipe folders found:      {folders_found}")
    print(f"Total images copied:     {total_copied}")
    print(f"Empty pipe folders:      {empty_folders or 'none'}")
    print(f"Non-numeric entries skipped: {skipped_non_numeric or 'none'}")
    print(f"Manifest written to:     {MANIFEST_PATH.relative_to(Path.home())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
