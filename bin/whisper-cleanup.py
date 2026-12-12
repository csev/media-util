#!/usr/bin/env python3
"""Apply *whisper-replacements* rules to whisper transcripts.

Replacements file naming
------------------------
Any file whose **name contains** ``whisper-replacements``. Examples that match:

    whisper-replacements
    whisper-replacements.txt
    dj4e-whisper-replacements
    course-whisper-replacements.txt

Rule format, one per line::

    incorrect => correct

Blank lines and ``#`` comments are ignored. Tabs are not allowed.
If several matching files sit in the same directory, all of them are loaded
(longest left-hand side first, so ``HTTP request`` wins over ``HTTP``).

Where files are found
---------------------
Unless you pass ``--replacements``, discovery uses the first directory that
contains any matching file (then every match in that directory). Each start
location is walked **upward** toward ``/``:

  1. extra start dirs (whisper-one: the media file's folder)
  2. ``$WHISPER_ROOT``
  3. ``$COURSE_ROOT``
  4. ``$MEDIA_ROOT``
  5. the current working directory

If still nothing, ``$HOME/*whisper-replacements*`` is the last resort
(home only; it does not walk up from home).

Typical course layout after ``source media.env``::

    $WHISPER_ROOT/whisper-replacements.txt
    $COURSE_ROOT/whisper-replacements.txt
    $HOME/whisper-replacements.txt

Usage
-----
With media.env sourced and no arguments::

    whisper-cleanup.py

cleans caption transcripts. ``$CAPTIONS_ROOT`` when set, otherwise
``$WHISPER_ROOT``. Split ``txt/`` ``vtt/`` ``srt/`` folders and a flat
captions tree (``.txt`` ``.vtt`` ``.srt`` side by side) are both accepted.
Pass ``--replacements PATH`` and/or explicit transcript files to override.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import re
import shutil
import sys
import tempfile


def parse_replacement_line(
    line: str,
    *,
    path: pathlib.Path | None = None,
    lineno: int | None = None,
) -> tuple[str, str] | None:
    """Parse one rule: ``from => to``.

    Blank lines and ``#`` comments are ignored. Tab-separated rules are an error.
    """
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None

    where = ""
    if path is not None and lineno is not None:
        where = f"{path}:{lineno}: "
    elif path is not None:
        where = f"{path}: "

    if "\t" in line:
        raise ValueError(
            f"{where}tab separators are not allowed; use 'incorrect => correct'"
        )

    if "=>" not in stripped:
        raise ValueError(
            f"{where}expected 'incorrect => correct', got: {stripped!r}"
        )

    left, right = stripped.split("=>", 1)
    left = left.strip()
    right = right.strip()
    if not left:
        raise ValueError(f"{where}empty left-hand side in: {stripped!r}")
    if left == right:
        return None
    return left, right


def load_replacements(path: pathlib.Path) -> list[tuple[str, str]]:
    replacements: list[tuple[str, str]] = []

    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            try:
                parsed = parse_replacement_line(line, path=path, lineno=lineno)
            except ValueError as exc:
                raise SystemExit(f"Error: {exc}") from exc
            if parsed is None:
                continue
            replacements.append(parsed)

    return replacements


def merge_replacements(paths: list[pathlib.Path]) -> list[tuple[str, str]]:
    replacements: list[tuple[str, str]] = []
    for path in paths:
        replacements.extend(load_replacements(path))
    # Longest-first prevents partial replacement collisions.
    replacements.sort(key=lambda x: len(x[0]), reverse=True)
    return replacements


TIMESTAMP_RE = re.compile(
    r"^\d\d:\d\d:\d\d[,.]\d\d\d\s+-->"
)

VTT_TIMESTAMP_RE = re.compile(
    r"^\d\d:\d\d\.\d\d\d\s+-->"
)

SRT_INDEX_RE = re.compile(r"^\d+$")


def is_caption_metadata(line: str) -> bool:
    stripped = line.strip()

    if not stripped:
        return True

    if stripped == "WEBVTT":
        return True

    if TIMESTAMP_RE.match(stripped):
        return True

    if VTT_TIMESTAMP_RE.match(stripped):
        return True

    if SRT_INDEX_RE.match(stripped):
        return True

    return False


def apply_replacements(text: str, replacements: list[tuple[str, str]], stats: dict) -> str:
    out = text

    for src, dst in replacements:
        count = out.count(src)

        if count > 0:
            stats[(src, dst)] = stats.get((src, dst), 0) + count
            out = out.replace(src, dst)

    return out


def cleanup_file(
    path: pathlib.Path,
    replacements: list[tuple[str, str]],
    make_backup: bool = False,
    report: bool = True,
) -> dict[tuple[str, str], int]:
    suffix = path.suffix.lower()

    stats: dict[tuple[str, str], int] = {}

    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    output = []

    for line in lines:
        if suffix in [".vtt", ".srt"]:
            if is_caption_metadata(line):
                output.append(line)
                continue

        cleaned = apply_replacements(line, replacements, stats)
        output.append(cleaned)

    if output == lines:
        return {}

    if make_backup:
        backup = path.with_suffix(path.suffix + ".raw")

        if not backup.exists():
            shutil.copy2(path, backup)

    with tempfile.NamedTemporaryFile(
        "w",
        delete=False,
        encoding="utf-8",
        dir=str(path.parent),
    ) as tmp:
        tmp.writelines(output)
        temp_name = tmp.name

    pathlib.Path(temp_name).replace(path)

    if report:
        print(f"UPDATED: {path}")

        if stats:
            print("Replacement counts:")
            for (src, dst), count in sorted(stats.items()):
                print(f"  {src} => {dst} ({count})")

    return stats


def find_matching_files_upward(pattern: str, start: pathlib.Path) -> list[pathlib.Path]:
    """Return all matches in the first directory that has any."""
    dir_path = start.resolve()
    while True:
        matches = sorted(dir_path.glob(pattern))
        matches = [p for p in matches if p.is_file()]
        if matches:
            return matches
        if dir_path.parent == dir_path:
            break
        dir_path = dir_path.parent
    return []


def default_whisper_root() -> pathlib.Path | None:
    value = os.environ.get("WHISPER_ROOT")
    if value:
        return pathlib.Path(value)
    course = os.environ.get("COURSE_ROOT")
    if course:
        candidate = pathlib.Path(course) / "whisper"
        if candidate.is_dir():
            return candidate
    cwd = pathlib.Path.cwd()
    if (cwd / "txt").is_dir() and (cwd / "vtt").is_dir():
        return cwd
    if (cwd / "whisper").is_dir():
        return cwd / "whisper"
    return None


def find_named_files(
    pattern: str,
    whisper_root: pathlib.Path | None,
    extra_starts: list[pathlib.Path] | None = None,
) -> list[pathlib.Path]:
    starts: list[pathlib.Path] = []
    if extra_starts:
        starts.extend(extra_starts)
    if whisper_root is not None:
        starts.append(whisper_root)
    for env_name in ("COURSE_ROOT", "MEDIA_ROOT"):
        value = os.environ.get(env_name)
        if value:
            starts.append(pathlib.Path(value))
    starts.append(pathlib.Path.cwd())
    home = pathlib.Path.home()

    seen: set[pathlib.Path] = set()
    for start in starts:
        resolved = start.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        matches = find_matching_files_upward(pattern, resolved)
        if matches:
            return matches

    home_matches = sorted(home.glob(pattern))
    return [p for p in home_matches if p.is_file()]


def find_replacements_files(
    whisper_root: pathlib.Path | None,
    extra_starts: list[pathlib.Path] | None = None,
) -> list[pathlib.Path]:
    return find_named_files("*whisper-replacements*", whisper_root, extra_starts)


def default_transcript_files(whisper_root: pathlib.Path | None) -> list[pathlib.Path]:
    import caption_paths

    root, explicit = caption_paths.resolve_captions_root()
    if root is None:
        root = whisper_root
        explicit = False
    if root is None:
        return []
    layout = caption_paths.caption_layout(root, explicit)
    return [path for path, _stem in caption_paths.iter_caption_files(root, layout)]


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Apply *whisper-replacements* rules to transcripts. "
            "With no args (and media.env sourced), cleans captions under "
            "$CAPTIONS_ROOT, or $WHISPER_ROOT when that is unset."
        )
    )

    parser.add_argument(
        "--replacements",
        action="append",
        default=None,
        help=(
            "Replacements file (repeatable). Default: discover files whose names "
            "contain 'whisper-replacements' under $WHISPER_ROOT / $COURSE_ROOT / cwd "
            "(walk parents), then $HOME."
        ),
    )

    parser.add_argument(
        "--backup",
        action="store_true",
        help="Keep a .raw backup of the original file before cleanup.",
    )

    parser.add_argument(
        "files",
        nargs="*",
        help=(
            "Transcript files to clean. Default: captions under $CAPTIONS_ROOT, "
            "or $WHISPER_ROOT/{txt,vtt,srt} when CAPTIONS_ROOT is unset."
        ),
    )

    args = parser.parse_args()
    whisper_root = default_whisper_root()

    if args.replacements:
        replacement_paths = [pathlib.Path(p) for p in args.replacements]
    else:
        replacement_paths = find_replacements_files(whisper_root)

    if not replacement_paths:
        print(
            "Error: no *whisper-replacements* file found. "
            "Pass --replacements PATH or add one under $WHISPER_ROOT.",
            file=sys.stderr,
        )
        return 1

    for path in replacement_paths:
        if not path.is_file():
            print(f"Error: replacements file not found: {path}", file=sys.stderr)
            return 1

    if args.files:
        files = [pathlib.Path(p) for p in args.files]
    else:
        files = default_transcript_files(whisper_root)
        if not files:
            import caption_paths

            root, _explicit = caption_paths.resolve_captions_root()
            where = root or whisper_root or "$CAPTIONS_ROOT / $WHISPER_ROOT"
            print(
                f"Error: no caption transcripts found under {where}. "
                "Source media.env or pass files explicitly.",
                file=sys.stderr,
            )
            return 1

    print("Replacements:")
    for path in replacement_paths:
        print(f"  {path}")
    print(f"Files: {len(files)}")

    replacements = merge_replacements(replacement_paths)
    if not replacements:
        print("Warning: no replacement rules loaded (empty or comment-only files).", file=sys.stderr)

    for filename in files:
        cleanup_file(
            pathlib.Path(filename),
            replacements,
            make_backup=args.backup,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
