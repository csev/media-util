#!/usr/bin/env python3
"""Transcribe a single media file next to itself, then run whisper-cleanup.

Usage:
    whisper-one.py input.mp4

Outputs (same folder as input):
    input.txt
    input.srt
    input.vtt

Vocabulary (fed into whisper-cli --prompt)
------------------------------------------
whisper-cli has no separate vocabulary option. The only hook is
``--prompt`` ("initial prompt"), so *whisper-vocabulary* terms plus
``$COURSE_HINT`` are concatenated into that flag. The media filename
is not included.

Any filename containing ``whisper-vocabulary``. Examples:

    whisper-vocabulary.txt
    dj4e-whisper-vocabulary
    course-whisper-vocabulary.txt

One term per line; ``#`` comments and blank lines are ignored. Search
is the same as replacements, starting at the media file's folder.
If none is found, transcription still runs with ``$COURSE_HINT`` only.

``$COURSE_HINT`` is always first and is never dropped. Vocabulary terms
are appended in file order. Whisper's initial prompt is only about 224
tokens, so later terms are omitted if the prompt would overflow.

Replacements (post-pass via whisper-cleanup.py)
-----------------------------------------------
Any filename containing ``whisper-replacements``. Search starts at the
media file's folder, then $WHISPER_ROOT / $COURSE_ROOT / $MEDIA_ROOT /
cwd / $HOME. Skips cleanup if none exists. Rule format:
``incorrect => correct``.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path


def load_cleanup():
    path = Path(__file__).resolve().parent / "whisper-cleanup.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("whisper_cleanup", path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def require_command(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        print(f"Error: {name} not found", file=sys.stderr)
        raise SystemExit(1)
    return path


def run_checked(cmd: list[str], *, quiet: bool = False) -> None:
    kwargs: dict = {}
    if quiet:
        kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.PIPE
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL, **kwargs)
    if result.returncode != 0:
        print(f"Error: command failed ({result.returncode}): {' '.join(cmd)}", file=sys.stderr)
        if quiet and result.stderr:
            sys.stderr.buffer.write(result.stderr)
        raise SystemExit(1)


def whisper_supports_prompt(whisper: str) -> bool:
    result = subprocess.run(
        [whisper, "--help"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    return "--prompt" in (result.stdout + result.stderr)


def load_vocab_terms(paths: list[Path]) -> list[str]:
    terms: list[str] = []
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            terms.append(stripped)
    return terms


# whisper-cli --prompt is capped at n_text_ctx/2, typically 224 tokens.
# Exact Whisper/whisper.cpp tokenization needs a loaded model (libwhisper
# whisper_tokenize); that is not lightweight, so we do not call it here.
PROMPT_TOKEN_LIMIT = 224
VOCAB_PROMPT_PREFIX = ". Technical vocabulary: "


def build_prompt(course_hint: str, terms: list[str]) -> str:
    if not terms:
        return course_hint
    return f"{course_hint}{VOCAB_PROMPT_PREFIX}{', '.join(terms)}"


def conservative_prompt_units(text: str) -> int:
    """Upper bound used only as a size safeguard, not a token count.

    Whisper BPE is byte-level and typically ~3-4 bytes/token for English.
    Counting ceil(utf-8 bytes / 2) overcounts so we stay under 224 tokens.
    """
    return (len(text.encode("utf-8")) + 1) // 2


def fit_vocab_terms(course_hint: str, terms: list[str]) -> tuple[list[str], int]:
    """Keep a prefix of terms that fits. COURSE_HINT is never dropped."""
    if not terms:
        return [], 0
    if conservative_prompt_units(build_prompt(course_hint, terms)) <= PROMPT_TOKEN_LIMIT:
        return terms, 0

    kept: list[str] = []
    for term in terms:
        candidate = kept + [term]
        if conservative_prompt_units(build_prompt(course_hint, candidate)) > PROMPT_TOKEN_LIMIT:
            break
        kept = candidate
    return kept, len(terms) - len(kept)


def report_config_files(label: str, paths: list[Path]) -> None:
    if paths:
        print(f"{label}:")
        for path in paths:
            print(f"  {path}")
    else:
        print(f"{label}: not found")


def apply_cleanup(files: list[Path], replacement_paths: list[Path], cleanup) -> None:
    if cleanup is None:
        print("→ whisper-cleanup.py not found, skipping cleanup")
        return
    if not replacement_paths:
        print("→ No *whisper-replacements* file found, skipping cleanup")
        return

    existing = [p for p in files if p.is_file()]
    if not existing:
        print("→ No transcript files to clean")
        return

    print("→ Applying whisper-cleanup replacements...")
    replacements = cleanup.merge_replacements(replacement_paths)
    if not replacements:
        print("Warning: no replacement rules loaded (empty or comment-only files).", file=sys.stderr)
        return

    updated: list[Path] = []
    counts: dict[tuple[str, str], int] | None = None
    for filename in existing:
        stats = cleanup.cleanup_file(
            filename, replacements, make_backup=False, report=False
        )
        if not stats:
            continue
        updated.append(filename)
        if counts is None:
            counts = stats

    if not updated:
        print("Cleanup: no changes")
        return

    suffixes = ", ".join(p.suffix.lstrip(".") for p in updated)
    print(f"Cleanup ({suffixes}):")
    if counts:
        for (src, dst), count in sorted(counts.items()):
            print(f"  {src} => {dst} ({count})")


def main() -> int:
    prog = Path(sys.argv[0]).name
    if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
        print(f"Usage: {prog} <media-file>")
        print("Outputs txt/srt/vtt next to the input.")
        print("Uses *whisper-vocabulary* for --prompt and *whisper-replacements* for cleanup.")
        return 0 if len(sys.argv) == 2 and sys.argv[1] in ("-h", "--help") else 1

    input_path = Path(sys.argv[1]).expanduser()
    if not input_path.is_file():
        print(f"Error: file not found: {input_path}", file=sys.stderr)
        return 1
    input_path = input_path.resolve()

    model = Path(os.environ.get("WHISPER_MODEL", Path.home() / "models/ggml-medium.bin"))
    model = model.expanduser()
    if not model.is_file():
        print(f"Error: model not found: {model}", file=sys.stderr)
        return 1

    require_command("ffmpeg")
    whisper = os.environ.get("WHISPER", "whisper-cli")
    require_command(whisper)

    stem = input_path.parent / input_path.stem
    wav = input_path.parent / f"{input_path.stem}-whisper.wav"
    outputs = [stem.with_suffix(".txt"), stem.with_suffix(".srt"), stem.with_suffix(".vtt")]
    course_hint = os.environ.get("COURSE_HINT", "Dr. Chuck, Chuck Severance")
    extra_starts = [input_path.parent]

    print(f"Processing: {input_path}")
    print(f"Model: {model}")
    print(f"COURSE_HINT: {course_hint}")
    print()

    cleanup = load_cleanup()
    vocab_paths: list[Path] = []
    replacement_paths: list[Path] = []
    if cleanup is None:
        print("whisper-cleanup.py not found; vocabulary discovery and cleanup will be skipped")
    else:
        whisper_root = cleanup.default_whisper_root()
        vocab_paths = cleanup.find_named_files(
            "*whisper-vocabulary*",
            whisper_root,
            extra_starts=extra_starts,
        )
        report_config_files("Vocabulary", vocab_paths)
        replacement_paths = cleanup.find_replacements_files(
            whisper_root,
            extra_starts=extra_starts,
        )
        report_config_files("Replacements", replacement_paths)
    print()

    whisper_cmd = [
        whisper,
        "-m",
        str(model),
        "-f",
        str(wav),
        "-of",
        str(stem),
        "-otxt",
        "-osrt",
        "-ovtt",
    ]
    supports_prompt = whisper_supports_prompt(whisper)
    if supports_prompt:
        vocab_terms = load_vocab_terms(vocab_paths)
        kept_terms, skipped = fit_vocab_terms(course_hint, vocab_terms)
        prompt = build_prompt(course_hint, kept_terms)
        if vocab_terms:
            print(
                f"Prompt: {course_hint} + {len(kept_terms)}/{len(vocab_terms)} vocabulary terms"
            )
            if skipped:
                print(f"Skipped {skipped} vocabulary terms due to Whisper prompt limit")
        else:
            print(f"Prompt: {course_hint}")
        whisper_cmd.extend(["--prompt", prompt])
        print()
    elif vocab_paths:
        print("NOTE: whisper-cli does not support --prompt; vocabulary will not be used")
        print()

    print("→ Extracting audio...")
    run_checked(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(wav),
        ],
        quiet=True,
    )

    print("→ Running whisper...")
    try:
        run_checked(whisper_cmd)
    finally:
        print("→ Removing temp wav...")
        wav.unlink(missing_ok=True)

    apply_cleanup(outputs, replacement_paths, cleanup)

    print()
    print("Done:")
    for path in outputs:
        print(f"  {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
