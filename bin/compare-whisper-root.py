#!/usr/bin/env python3
"""Compare whisper/ artifacts against MEDIA_ROOT; optionally remove orphans."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import caption_paths  # noqa: E402
import compare_common as common  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Report caption and desc files whose matching media no longer exists "
            "under MEDIA_ROOT. Use --remove to delete them."
        )
    )
    parser.add_argument(
        "--media-root",
        type=Path,
        default=None,
        help="Media binary tree (default: $MEDIA_ROOT)",
    )
    parser.add_argument(
        "--whisper-root",
        type=Path,
        default=None,
        help="Whisper tree for desc/ (default: $WHISPER_ROOT)",
    )
    parser.add_argument(
        "--captions-root",
        type=Path,
        default=None,
        help="Captions folder (default: $CAPTIONS_ROOT, else $WHISPER_ROOT)",
    )
    parser.add_argument(
        "--remove",
        action="store_true",
        help="Delete orphan whisper artifacts",
    )
    return parser.parse_args()


def default_whisper_root() -> Path:
    import os

    value = os.environ.get("WHISPER_ROOT")
    if not value:
        raise SystemExit(
            "Error: set WHISPER_ROOT (source media.env) or pass --whisper-root"
        )
    return Path(value)


def main() -> int:
    args = parse_args()
    bootstrap = common.load_bootstrap()

    media_root = args.media_root or common.default_media_root()
    whisper_root = args.whisper_root or default_whisper_root()
    if args.captions_root is not None:
        captions_root = args.captions_root
        explicit = True
    else:
        captions_root, explicit = caption_paths.resolve_captions_root()
        if captions_root is None:
            captions_root = whisper_root
            explicit = False
    layout = caption_paths.caption_layout(captions_root, explicit)

    media_files = bootstrap.scan_media_root(media_root)
    media_stems = {Path(name).with_suffix("").as_posix() for name in media_files}

    print(f"MEDIA_ROOT:    {media_root} ({len(media_files)} media files)")
    print(f"whisper root:  {whisper_root}")
    print(f"captions root: {captions_root} ({layout})")

    orphans: list[tuple[Path, str]] = []
    present = 0

    def consider(path: Path, stem: str, label: str) -> None:
        nonlocal present
        if stem in media_stems:
            present += 1
        else:
            orphans.append((path, label))

    for path, stem in caption_paths.iter_caption_files(captions_root, layout):
        consider(path, stem, str(path.relative_to(captions_root)))

    desc_root = whisper_root / "desc"
    if desc_root.is_dir():
        for path in sorted(desc_root.rglob("*")):
            if not path.is_file() or path.name.startswith("."):
                continue
            stem = path.relative_to(desc_root).with_suffix("").as_posix()
            consider(path, stem, str(path.relative_to(whisper_root)))

    problems = common.section(
        "Caption or desc files with no matching MEDIA_ROOT file",
        [label for _path, label in orphans],
    )
    print(f"\nCaption and desc files still matched to MEDIA_ROOT: {present}")

    if args.remove and orphans:
        for path, label in orphans:
            path.unlink()
            print(f"REMOVED: {label}")

        print(f"\nRemoved {len(orphans)} orphan caption or desc file(s).")
        return 0

    return common.summary_and_exit(problems)


if __name__ == "__main__":
    sys.exit(main())
