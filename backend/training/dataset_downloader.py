"""Dataset downloader for the Mars-Shot-X Brain MRI GitHub repository.

Downloads ONLY from:
    https://github.com/Sanvitha174/Mars-Shot-X-Dataset-

Supports:
  1. Full repository ZIP download (--mode zip)
  2. Stratified concurrent file download (--mode stratified --per-class N)
     useful on constrained networks when a fast, balanced real subset is needed.
"""

from __future__ import annotations

import argparse
import shutil
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

REPO_OWNER = "Sanvitha174"
REPO_NAME = "Mars-Shot-X-Dataset-"
BRANCH = "main"
ZIP_URL = f"https://github.com/{REPO_OWNER}/{REPO_NAME}/archive/refs/heads/{BRANCH}.zip"
TREE_API_URL = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/git/trees/{BRANCH}?recursive=1"
RAW_BASE_URL = f"https://raw.githubusercontent.com/{REPO_OWNER}/{REPO_NAME}/{BRANCH}"

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data" / REPO_NAME


def download_full_zip(dest_dir: Path) -> None:
    zip_path = dest_dir.parent / "mars_shot_x_main.zip"
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading full dataset archive from {ZIP_URL} ...")
    t0 = time.time()
    downloaded = 0
    with requests.get(ZIP_URL, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        with zip_path.open("wb") as f:
            for chunk in resp.iter_content(chunk_size=128 * 1024):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if downloaded % (10 * 1024 * 1024) < 128 * 1024:
                        mb = downloaded / (1024 * 1024)
                        print(f"  downloaded {mb:.1f} MB ({time.time() - t0:.1f}s)...")

    print(f"Extracting {zip_path.name} ({downloaded / (1024 * 1024):.1f} MB)...")
    temp_extract = dest_dir.parent / "_extract_tmp"
    shutil.rmtree(temp_extract, ignore_errors=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(temp_extract)

    extracted_root = next(temp_extract.iterdir())
    if dest_dir.exists():
        shutil.rmtree(dest_dir, ignore_errors=True)
    shutil.move(str(extracted_root), str(dest_dir))
    shutil.rmtree(temp_extract, ignore_errors=True)
    zip_path.unlink(missing_ok=True)
    print(f"Dataset extracted to {dest_dir}")


def _fetch_one(rel_path: str, dest_dir: Path, session: requests.Session) -> tuple[str, bool, str]:
    target = dest_dir / rel_path
    if target.exists() and target.stat().st_size > 0:
        return rel_path, True, "cached"
    url = f"{RAW_BASE_URL}/{rel_path}"
    target.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            r = session.get(url, timeout=25)
            if r.status_code == 200 and len(r.content) > 0:
                target.write_bytes(r.content)
                return rel_path, True, "downloaded"
        except Exception:
            if attempt == 2:
                return rel_path, False, "failed"
            time.sleep(0.5 * (attempt + 1))
    return rel_path, False, "failed"


def download_stratified(dest_dir: Path, per_class: int, workers: int = 12) -> None:
    print(f"Fetching repository file tree from {TREE_API_URL} ...")
    resp = requests.get(TREE_API_URL, timeout=30)
    resp.raise_for_status()
    tree = resp.json().get("tree", [])

    by_class: dict[str, list[str]] = {}
    for entry in tree:
        if entry.get("type") != "blob":
            continue
        path = entry["path"]
        if not path.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        parts = path.split("/")
        if len(parts) < 2:
            continue
        cls = parts[-2]
        by_class.setdefault(cls, []).append(path)

    selected: list[str] = []
    for cls in sorted(by_class):
        files = sorted(by_class[cls])
        if per_class <= 0 or per_class >= len(files):
            chosen = files
        else:
            # Evenly spaced deterministic selection across the sorted class folder
            step = len(files) / per_class
            chosen = [files[int(i * step)] for i in range(per_class)]
        print(f"  Class '{cls}': selecting {len(chosen)} / {len(files)} images")
        selected.extend(chosen)

    t0 = time.time()
    ok = 0
    failed = 0
    session = requests.Session()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = [ex.submit(_fetch_one, rel, dest_dir, session) for rel in selected]
        for idx, fut in enumerate(as_completed(futures), start=1):
            _, success, _ = fut.result()
            if success:
                ok += 1
            else:
                failed += 1
            if idx % 25 == 0 or idx == len(selected):
                print(
                    f"  Progress: {idx}/{len(selected)} (ok={ok}, failed={failed}, "
                    f"{time.time() - t0:.1f}s)"
                )

    print(f"Finished stratified download: {ok} saved, {failed} failed -> {dest_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download Mars-Shot-X Brain MRI dataset")
    parser.add_argument("--mode", choices=["zip", "stratified"], default="zip")
    parser.add_argument(
        "--per-class",
        type=int,
        default=0,
        help="Images per class for stratified mode (0 = all images).",
    )
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()

    if args.mode == "zip":
        download_full_zip(DATA_DIR)
    else:
        download_stratified(DATA_DIR, per_class=args.per_class, workers=args.workers)


if __name__ == "__main__":
    main()
