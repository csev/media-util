#!/usr/bin/env python3
"""Locate caption transcripts in either media-util or tsugi-media layout.

``CAPTIONS_ROOT`` is the folder that holds ``.txt``, ``.vtt``, and ``.srt``.
When it is unset, the folder is ``WHISPER_ROOT``.

Two layouts are accepted, picked from what is already on disk:

* split — ``txt/``, ``vtt/``, and ``srt/`` under the folder (media-util)
* flat — ``<same path as the video>.txt/.vtt/.srt`` side by side (tsugi-media)

An empty folder follows the historical default: split under ``WHISPER_ROOT``,
flat when ``CAPTIONS_ROOT`` is set. Descriptions stay in ``WHISPER_ROOT/desc``
either way.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

KIND_DIRS = ("txt", "vtt", "srt")
CAPTION_SUFFIXES = {".txt", ".vtt", ".srt"}
SKIP_DIR_NAMES = {"desc", "archive", ".whisper-tmp"}
SKIP_FILE_NAMES = {"whisper-batch.log"}


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name, "").strip()
    if not value:
        return None
    return Path(value).expanduser()


def resolve_captions_root() -> tuple[Path | None, bool]:
    """Return ``(folder, explicit)``. ``explicit`` is true when ``CAPTIONS_ROOT`` is set."""
    explicit = _env_path("CAPTIONS_ROOT")
    if explicit is not None:
        return explicit, True
    return _env_path("WHISPER_ROOT"), False


def _has_split_dirs(root: Path) -> bool:
    return any((root / name).is_dir() for name in KIND_DIRS)


def _is_caption_file(path: Path) -> bool:
    if not path.is_file() or path.name.startswith("."):
        return False
    if path.name in SKIP_FILE_NAMES:
        return False
    if "whisper-vocabulary" in path.name or "whisper-replacements" in path.name:
        return False
    return path.suffix.lower() in CAPTION_SUFFIXES


def _has_flat_captions(root: Path) -> bool:
    if not root.is_dir():
        return False
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name
            for name in dirnames
            if not name.startswith(".") and name not in SKIP_DIR_NAMES and name not in KIND_DIRS
        ]
        rel = Path(dirpath).resolve().relative_to(root.resolve())
        if rel.parts and rel.parts[0] in SKIP_DIR_NAMES | set(KIND_DIRS):
            dirnames[:] = []
            continue
        for name in filenames:
            if _is_caption_file(Path(dirpath) / name):
                return True
    return False


def caption_layout(root: Path, explicit: bool) -> str:
    """Return ``split`` or ``flat`` for this captions folder."""
    if root.is_dir() and _has_split_dirs(root):
        return "split"
    if root.is_dir() and _has_flat_captions(root):
        return "flat"
    return "flat" if explicit else "split"


def caption_dirs(root: Path, layout: str) -> dict[str, Path]:
    """Directories that receive ``.txt``, ``.vtt``, and ``.srt``."""
    if layout == "flat":
        return {kind: root for kind in KIND_DIRS}
    return {kind: root / kind for kind in KIND_DIRS}


def stem_of(path: Path, root: Path, layout: str) -> str:
    """Media-relative stem (no suffix) for a caption file."""
    resolved = path.resolve()
    base = root.resolve()
    if layout == "split":
        for kind in KIND_DIRS:
            kind_root = (root / kind).resolve()
            try:
                rel = resolved.relative_to(kind_root)
            except ValueError:
                continue
            return rel.with_suffix("").as_posix()
    rel = resolved.relative_to(base)
    return rel.with_suffix("").as_posix()


def iter_caption_files(root: Path, layout: str):
    """Yield ``(path, stem)`` for txt, vtt, and srt captions."""
    if not root.is_dir():
        return
    if layout == "split":
        for kind in KIND_DIRS:
            kind_root = root / kind
            if not kind_root.is_dir():
                continue
            for path in sorted(kind_root.rglob("*")):
                if _is_caption_file(path) and path.suffix.lower() == f".{kind}":
                    yield path, stem_of(path, root, layout)
        return
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name
            for name in dirnames
            if not name.startswith(".") and name not in SKIP_DIR_NAMES and name not in KIND_DIRS
        ]
        rel = Path(dirpath).resolve().relative_to(root.resolve())
        if rel.parts and rel.parts[0] in SKIP_DIR_NAMES | set(KIND_DIRS):
            dirnames[:] = []
            continue
        for name in filenames:
            path = Path(dirpath) / name
            if _is_caption_file(path):
                found.append(path)
    for path in sorted(found):
        yield path, stem_of(path, root, layout)


def sh_quote(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"


def shell_exports() -> str:
    root, explicit = resolve_captions_root()
    if root is None:
        raise SystemExit("CAPTIONS_ROOT or WHISPER_ROOT is required")
    layout = caption_layout(root, explicit)
    dirs = caption_dirs(root, layout)
    lines = [
        f"CAPTIONS_ROOT={sh_quote(str(root))}",
        f"CAPTION_LAYOUT={sh_quote(layout)}",
        f"TXT_DIR={sh_quote(str(dirs['txt']))}",
        f"VTT_DIR={sh_quote(str(dirs['vtt']))}",
        f"SRT_DIR={sh_quote(str(dirs['srt']))}",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    if "--shell" in sys.argv[1:]:
        sys.stdout.write(shell_exports())
        return 0
    root, explicit = resolve_captions_root()
    if root is None:
        print("CAPTIONS_ROOT or WHISPER_ROOT is required", file=sys.stderr)
        return 1
    layout = caption_layout(root, explicit)
    print(f"captions: {root}")
    print(f"layout:   {layout} ({'CAPTIONS_ROOT' if explicit else 'WHISPER_ROOT'})")
    count = 0
    for path, stem in iter_caption_files(root, layout):
        count += 1
    print(f"files:    {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
