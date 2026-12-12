# media-util

Shared tooling for lecture media across teaching sites (DJ4E, PY4E, CC4E, etc.).

**Day-to-day use:** source the course `media.env`, then run the workflow below.
Course-specific data (playlist dumps, vocabulary, `lessons.json`, `media.yaml`)
stays in each course repository. Shared scripts live here.

## Quick reference

Print this cheat sheet anytime (after `media.env` is on `PATH`):

```bash
media-help
```

Always start with:

```bash
source /Users/csev/htdocs/dj4e/media.env
cd /Users/csev/htdocs/dj4e
```

| I want to… | Command |
|---|---|
| Dump YouTube playlist | `dump-youtube-playlist.sh` |
| Dump Kaltura playlist | `dump-kaltura-playlist.py` |
| Diff lessons ↔ playlist JSONL | `compare-lessons-youtube.py` |
| Diff lessons ↔ MEDIA_ROOT | `compare-lessons-root.py` |
| Generate vocabulary file | `tar cfv lectures.tar lectures` then use ChatGPT |
| Transcribe lessons only | `whisper-lessons` |
| Generate substitutions | `tar cfv whisper.tar whisper` then use ChatGPT |
| Clean transcript mis-hears | `whisper-cleanup.py` |
| Generate AI title/tags/desc | `whisper-desc` (requires `ollama serve`) |
| Build/Rebuild media.yaml (reads whisper) | `bootstrap-media-yaml.py` |
| Refresh size/md5/sha256/duration/creation from disk | `update-media-meta-from-fs.py` |
| Update media.yaml titles → lessons.json | `update-lessons-from-media-yaml.py` |

At this point `media.yaml` is the course of truth.   We can get the titles,
descriptions, and tags uploaded into the YouTube playlist.

| I want to… | Command |
|---|---|
| Test YouTube OAuth | `test-youtube-oauth.py` |
| YouTube apply | `update-youtube-from-media-yaml.py --apply` |
| YouTube apply (playlist only) | `update-youtube-from-media-yaml.py --apply --only-playlist` |
| YouTube apply one change | `update-youtube-from-media-yaml.py --apply --limit 1` |
| YouTube apply one video | `update-youtube-from-media-yaml.py --apply --only VIDEO_ID` |

Once things are all in sync or things are updated, we can check for drift between
the media folder, transcriptions in `whisper`, `lessons.json`, `media.yaml`,
and YouTube as things get edited independently.

| I want to… | Command |
|---|---|
| Download latest YouTube playlist | `dump-youtube-playlist.sh` |
| Diff lessons ↔ media.yaml | `compare-lessons.py` |
| Diff media.yaml ↔ MEDIA_ROOT | `compare-media-root.py` |
| Diff media.yaml ↔ playlist | `compare-youtube.py` |
| Clean orphan whisper files | `compare-whisper-root.py` / `--remove` |

## Prerequisites

See [INSTALL.md](INSTALL.md) for Mac install steps for:

- `ffmpeg` / `ffprobe`
- `yt-dlp`
- `whisper-cli` (whisper.cpp) + ggml model
- Ollama + a local model (default `qwen3:4b`)
- Python packages (`pip3 install -r requirements.txt`): `ruamel.yaml` plus
  Google API libraries for YouTube updates

## Per-course setup

Each course keeps a `media.env` that puts this repo's `bin/` on `PATH` and
sets course paths. Example (`/Users/csev/htdocs/dj4e/media.env`):

```bash
export MEDIA_UTIL=/Users/csev/htdocs/media-util
case ":$PATH:" in
  *":$MEDIA_UTIL/bin:"*) ;;
  *) export PATH="$MEDIA_UTIL/bin:$PATH" ;;
esac

export COURSE_ROOT=/Users/csev/htdocs/dj4e
export MEDIA_ROOT=/Users/csev/Desktop/teach/dj4e-media
export WHISPER_ROOT=/Users/csev/Desktop/teach/dj4e-media/whisper
export MEDIA_YAML=/Users/csev/Desktop/teach/dj4e-media/media.yaml
export YOUTUBE_DIR=/Users/csev/htdocs/dj4e/youtube
export YOUTUBE_PLAYLIST='https://www.youtube.com/playlist?list=PLlRFEj9H3Oj5e-EH0t3kXrcdygrL9-u-Z'
export COURSE_HINT='Django for Everybody, DJ4E, Django, Python, web development, Dr. Chuck, Chuck Severance'
export TITLE_PREFIX='DJ'
export EXTRA_TAGS='dj4e, dj4e-lecture'
export EXTRA_DESCRIPTION='For more materials, auto graders, and more courses, please see www.masterprogrammer.com.'
```

Optional: `./bin/install-symlinks.sh` also links tools into `~/bin`.

## Main workflow

Run from the course www root after sourcing `media.env`.

```bash
source /Users/csev/htdocs/dj4e/media.env
cd /Users/csev/htdocs/dj4e
```

### 1. Download the existing YouTube playlist

```bash
dump-youtube-playlist.sh
```

Writes `$YOUTUBE_DIR/youtube-playlist.jsonl` (ids, titles, descriptions, durations).
Members-only / blocked playlist items may make `yt-dlp` exit non-zero; the dump
script still keeps whatever entries it could fetch.

### 1b. Download the existing Kaltura / MediaSpace playlist

```bash
dump-kaltura-playlist.py
```

Writes `$KALTURA_DIR/kaltura-playlist.jsonl` (or `$COURSE_ROOT/kaltura/…`)
using the public MediaSpace page — no admin secret required. Needs
`KALTURA_PLAYLIST_URL` / `KALTURA_PLAYLIST_ID` in `media.env`.

### 2. Align `lessons.json` and `MEDIA_ROOT`

```bash
compare-lessons-root.py
```

Fix mismatches until this is clean: missing media on disk, unreferenced files under
`MEDIA_ROOT`, conflicting titles/youtube ids inside `lessons.json`. Move
superseded media aside (for example into a `*-media-old` tree) and update
`lessons.json` paths as needed. This step does **not** touch `media.yaml`.

### 3. Clean orphan whisper artifacts

```bash
compare-whisper-root.py          # report
compare-whisper-root.py --remove # delete orphans
```

Removes `whisper/{txt,vtt,srt,desc}/...` entries whose matching media file is
no longer under `MEDIA_ROOT`.

### 4. Transcribe new / missing media

All media under `MEDIA_ROOT`:

```bash
whisper-media.sh
```

Or only media referenced by `lessons.json`:

```bash
whisper-lessons
```

Both write transcripts under `$CAPTIONS_ROOT` when that is set, and under
`$WHISPER_ROOT` otherwise. A folder that already has `txt/`, `vtt/`, and
`srt/` keeps that split. A captions folder (or an empty `$CAPTIONS_ROOT`)
gets `.txt`, `.vtt`, and `.srt` side by side, with the same relative path
as the video. Existing transcripts are skipped unless you pass `--force`.

Optional cleanup of Whisper mis-hears (after or during transcription):

```bash
whisper-cleanup.py
```

Rules live in a `*whisper-replacements*` file under `$WHISPER_ROOT` (searched
upward). Format is **only**:

```text
incorrect => correct
```

Tab or space separation is an error. Blank lines and `#` comments are ignored.

### 5. Generate titles, tags, and descriptions with Ollama

Start Ollama if it is not already running, then:

```bash
ollama serve   # if needed
whisper-desc
```

Uses `$WHISPER_ROOT` from `media.env` (no need to `cd whisper`).
Reads the `.txt` caption (from `$CAPTIONS_ROOT` when set) and writes
`desc/...` under `$WHISPER_ROOT` with the same relative name:

```
title

tag1, tag2, tag3

two paragraph description
```

Title / tags / description are sanitized for YouTube (no HTML-like
`<tags>` or raw angle brackets). Tags shorter than 3 characters are dropped
(YouTube rejects them anyway). Defaults: model `qwen3:4b` at
`http://localhost:11434`. Use `--force` to overwrite existing `desc/` files.

### 6. Build `media.yaml`

```bash
bootstrap-media-yaml.py
```

Builds / refreshes `media.yaml` from:

- `MEDIA_ROOT` (inventory: every `.mov` / `.mp4` / `.m4v`;
  top-level `archive/` is skipped)
- `lessons.json` (optional `TITLE_PREFIX` / `TOKEN nn.mm` and youtube ids;
  Review wording is lessons-only and is **not** stored in `media.yaml`)
- `youtube/youtube-playlist.jsonl` (youtube id / description matching)
- `WHISPER_ROOT/desc/...` (AI title, tags, description from `whisper-desc`)

`media.yaml` is the shared publish surface for each lecture (YouTube now;
Kaltura later). Course extras and AI metadata are baked onto each entry so
upload tools only need to read `media.yaml`.

Titles:

- `title` — course-facing title from `lessons.json` (plus optional `TITLE_PREFIX`
  / `TOKEN nn.mm` and `(m:ss)` duration)
- `ai_title` — AI-generated title from `whisper/desc` (kept for comparison;
  does **not** overwrite `title`)

Falls back to the cleaned lessons.json title body when composing either field.
Also records `size`, `md5`, `sha256`, `duration`, and `duration_text` from disk.

Description priority: AI `whisper/desc` if present, else YouTube playlist
(empty fields only, unless `--force-youtube`). Tags come from AI `whisper/desc`
when present (comma-separated string). Course `EXTRA_TAGS` / `EXTRA_DESCRIPTION`
from `media.env` are appended onto each entry (and also stored as top-level
`extra_tags` / `extra_description`). `youtube_id` prefers a playlist match, then
the `lessons.json` youtube id for the same media path (including unlisted
videos that are not on the playlist). A `media.yaml` youtube_id that is already
on the playlist is kept over `lessons.json` (`--force-youtube` to overwrite).
`kaltura_id` is preserved.

Top-level globals are copied from `media.env` on each run:

`course_root`, `media_root`, `whisper_root`, `youtube_dir`, `youtube_playlist`,
`course_hint`, `title_prefix`, `extra_tags`, and `extra_description`.

### 7. Update titles in `lessons.json`

```bash
update-lessons-from-media-yaml.py          # write
update-lessons-from-media-yaml.py --dry-run
```

Copies `media.yaml` titles onto `lessons.json` entries that have a `media`
path. Review stays a **lessons.json-only** concept:

- If the old title was a review (`Review:…` / `(review)`), the new title is
  `Review: <media.yaml title>` and `"review": true` is set.
- Non-review entries get the media.yaml title as-is (no `review` key).

### 8. Push titles / descriptions / tags to YouTube (optional)

Requires a Google Cloud OAuth **Desktop** client with YouTube Data API v3
enabled. Save the client JSON as `~/.ssh/youtube_client_secret.json` (or set
`YOUTUBE_CLIENT_SECRETS`).

```bash
pip3 install -r /Users/csev/htdocs/media-util/requirements.txt
test-youtube-oauth.py                     # smoke-test OAuth + API
update-youtube-from-media-yaml.py              # dry-run diffs
update-youtube-from-media-yaml.py --apply      # write to YouTube
update-youtube-from-media-yaml.py --apply --only-playlist
update-youtube-from-media-yaml.py --apply --limit 1
update-youtube-from-media-yaml.py --apply --only VIDEO_ID
```

Updates title, description, and tags from each `media.yaml` entry (including
any `EXTRA_*` content already baked in by bootstrap). `--only-playlist` limits
updates to youtube ids present in `youtube/youtube-playlist.jsonl` (skips
unlisted / off-playlist videos). If an entry has no tags,
existing YouTube tags are left alone. Tags shorter than 3 characters are
dropped. If title/description already match and `videos.list` returns no tags,
tag-only retries are skipped (the API often omits tags even when set; use
`--force-tags` to push anyway). Stops immediately if the YouTube API
quota is exceeded. First OAuth run opens a browser; the token is cached at
`$YOUTUBE_DIR/youtube-oauth-token.json`.

### 9. Upload lectures to Kaltura (optional)

Requires a Kaltura **admin secret** for the partner. Set in `media.env`:

```bash
export KALTURA_PARTNER_ID=1038472
export KALTURA_SERVICE_URL='https://www.kaltura.com'
# export KALTURA_CATEGORY_ID=…      # optional MediaSpace / category folder
# export KALTURA_PLAYLIST_ID=…      # optional static playlist
```

Put the admin secret in `~/.ssh/kaltura_admin_secret` (one line) or
`KALTURA_ADMIN_SECRET`.

```bash
pip3 install -r /Users/csev/htdocs/media-util/requirements.txt
test-kaltura.py                                  # smoke-test session
upload-kaltura-from-media-yaml.py                # dry-run missing kaltura_id
upload-kaltura-from-media-yaml.py --apply --limit 1
compare-kaltura.py                               # diff media.yaml ↔ Kaltura
```

Uploads each `media.yaml` entry with a null/empty `kaltura_id`. Metadata
comes from the YAML entry (title, description, tags). The relative media path
is stored as Kaltura `referenceId`. After each successful upload the new entry
id is written back to `media.yaml` as `kaltura_id`. Use `--adopt` if Kaltura
already has that `referenceId` and you only need to record the id.

## Course layout

```
course-www/
  media.env                  # source this first
  lessons.json
  media.yaml                 # generated by bootstrap-media-yaml.py
  youtube/
    youtube-playlist.jsonl   # from dump-youtube-playlist.sh
    youtube-oauth-token.json # after first OAuth consent (gitignored)
  kaltura/
    kaltura-playlist.jsonl   # from dump-kaltura-playlist.py
  whisper/
    *whisper-vocabulary*     # optional, searched upward
    *whisper-replacements*   # optional cleanup rules (`incorrect => correct`)
    txt/...
    vtt/...
    srt/...
    desc/...                 # from whisper-desc (title / tags / description)
```

`MEDIA_YAML` and `WHISPER_ROOT` may point outside the course tree. DJ4E keeps
`media.yaml` and `whisper/` under `MEDIA_ROOT` (`~/Desktop/teach/dj4e-media`);
`media.env` stays in the course repository.

OAuth client secret (not in the course tree):

```text
~/.ssh/youtube_client_secret.json
```

Media binaries usually live outside the www tree, for example:

```
~/Desktop/teach/dj4e-media/lesson-02-http/...
```

## Commands

| Command | Purpose |
|---|---|
| `media-help` | Dump common commands cheat sheet |
| `dump-youtube-playlist.sh` | Dump YouTube playlist metadata to JSONL |
| `dump-kaltura-playlist.py` | Dump public Kaltura/MediaSpace playlist to JSONL (no admin secret) |
| `test-youtube-oauth.py` | Smoke-test OAuth client + YouTube API access |
| `update-youtube-from-media-yaml.py` | Push `media.yaml` titles, descriptions, and tags to YouTube |
| `update-lessons-from-media-yaml.py` | Copy `media.yaml` titles + `kaltura_id` into `lessons.json` (Review stays in lessons) |
| `test-kaltura.py` | Smoke-test Kaltura partner + admin secret |
| `upload-kaltura-from-media-yaml.py` | Upload missing `kaltura_id` entries; write ids back |
| `compare-kaltura.py` | Diff `media.yaml` vs Kaltura API (`referenceId` / ids; needs secret) |
| `compare-kaltura-to-media-yaml.py` | Scrape public MediaSpace playlist ↔ `media.yaml` (no API key) |
| `compare-lessons-root.py` | Diff `lessons.json` vs `MEDIA_ROOT` |
| `compare-lessons-youtube.py` | Diff `lessons.json` vs YouTube playlist JSONL |
| `compare-whisper-root.py` | Diff whisper artifacts vs `MEDIA_ROOT` (`--remove` orphans) |
| `whisper-media.sh` | Recursively transcribe all media under `MEDIA_ROOT` |
| `whisper-lessons` | Transcribe only media paths listed in `lessons.json` |
| `whisper-desc` | Generate title/tags/description via Ollama |
| `whisper-cleanup.py` | Apply `*whisper-replacements*` (`incorrect => correct`) to txt/vtt/srt |
| `bootstrap-media-yaml.py` | Build/refresh `media.yaml` (AI titles/tags/descriptions) |
| `whisper-one.py` | Transcribe a single media file next to itself |
| `whisper-folder.sh` | Transcribe top-level media in the current folder |
| `compare-media-root.py` | Diff `MEDIA_ROOT` vs `media.yaml` (after bootstrap) |
| `compare-youtube.py` | Diff playlist JSONL vs `media.yaml` (after bootstrap) |
| `compare-lessons.py` | Diff `lessons.json` vs `media.yaml` (after bootstrap) |

## Environment reference

| Variable | Used by | Meaning |
|---|---|---|
| `MEDIA_UTIL` | `media.env` | Path to this repo; its `bin/` is prepended to `PATH` |
| `COURSE_ROOT` | `media.env` | Course www root (pwd check) |
| `MEDIA_ROOT` | whisper / compare / bootstrap | Media binary tree (`archive/` skipped) |
| `WHISPER_ROOT` | whisper tools / `whisper-desc` / cleanup | Vocabulary, replacements, `desc/`, and logs. Also the caption tree when `CAPTIONS_ROOT` is unset |
| `CAPTIONS_ROOT` | whisper-media / cleanup / compare / whisper-desc | Optional caption folder. Unset uses `WHISPER_ROOT`. Split `txt/` `vtt/` `srt/` or flat `.txt` `.vtt` `.srt` are both accepted |
| `YOUTUBE_DIR` | dump / bootstrap / YouTube update | Course `youtube/` folder |
| `YOUTUBE_PLAYLIST` | `dump-youtube-playlist.sh` | Course playlist URL |
| `YOUTUBE_PLAYLIST_JSONL` | dump / bootstrap | Optional override for the JSONL path |
| `YOUTUBE_CLIENT_SECRETS` | OAuth tools | OAuth client JSON (default `~/.ssh/youtube_client_secret.json`) |
| `YOUTUBE_TOKEN` | OAuth tools | OAuth token cache path |
| `KALTURA_PARTNER_ID` | Kaltura tools | Partner id |
| `KALTURA_SERVICE_URL` | Kaltura tools | API host (default `https://www.kaltura.com`) |
| `KALTURA_ADMIN_SECRET` | Kaltura tools | Admin API secret (or secret file) |
| `KALTURA_SECRET_FILE` | Kaltura tools | Default `~/.ssh/kaltura_admin_secret` |
| `KALTURA_CATEGORY_ID` | upload / compare | Optional category to attach / scan |
| `KALTURA_PLAYLIST_ID` | dump / upload / compare | Static playlist id |
| `KALTURA_PLAYLIST_URL` | dump / compare | Public MediaSpace playlist URL |
| `KALTURA_DIR` | `dump-kaltura-playlist.py` | Course `kaltura/` folder for JSONL dump |
| `KALTURA_PLAYLIST_JSONL` | dump | Optional override for the JSONL path |
| `KALTURA_USER_ID` | Kaltura session | Session user (default `media-util`) |
| `COURSE_HINT` | `whisper-media.sh`, `whisper-folder.sh` | Prompt context for Whisper |
| `TITLE_PREFIX` | bootstrap | Course title token (`DJ`, …); empty = no prefix (CC4E) |
| `TITLE_ORDINAL_START` | bootstrap | First folder `nn` in `TOKEN nn.mm` (default `1`; use `0` for `00.mm`) |
| `EXTRA_TAGS` | bootstrap | Appended to each entry's tags; also stored as `extra_tags` |
| `EXTRA_DESCRIPTION` | bootstrap | Appended to each entry's description; also `extra_description` |
| `MODEL` / `WHISPER_MODEL` | whisper scripts | ggml model path |
| `OLLAMA_MODEL` / `OLLAMA_HOST` | `whisper-desc` | Local LLM for descriptions |
| `CLEANUP_PY` | whisper scripts | Override path to cleanup tool |
| `MEDIA_YAML` | bootstrap / update / sync | Optional override for `media.yaml` |
| `LESSONS_JSON` | compare / sync | Optional override for `lessons.json` |
