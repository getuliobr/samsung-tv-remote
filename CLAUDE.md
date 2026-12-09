# CLAUDE.md

Tooling to control two TVs from this computer: a Samsung Tizen TV (tested: QN55QN700B, Tizen 6.5) with
`remote.py`, and an Android TV (tested: TCL "BeyondTV") with `atv.py`. See README.md for the full picture; this
file covers how to work in the repo.

## Running things

- Python 3.9+, venv at `.venv` (`.venv/bin/pip install -r requirements.txt`). Run tools as `.venv/bin/python …`.
- **Any command that talks to the TV or the LAN must run with the Bash sandbox disabled**
  (`dangerouslyDisableSandbox: true`). In the sandbox it fails with "No route to host"; that is not the TV.
- TV addresses and pairing credentials are in `tv_config.json` (Samsung), `atv_config.json` and `atv_cert/`
  (Android TV), all git-ignored. Never print, log or commit them.
- The user is often watching the TV. Don't send keys, change volume, launch apps or power it off as a "test"
  unless asked; prefer read-only checks (`info`, `apps`, `volume`, `shot`; on the Android TV `info`, `volume`).
- When a request doesn't say which TV and the conversation doesn't make it clear, use the Samsung (the
  default TV).
- Replies to the user: Brazilian Portuguese when they write in Portuguese.

## Day-to-day control

Use the project skills in `.claude/skills/` (`tv-control`, `tv-youtube`); they list the commands, what works
on each TV and how to verify actions. To look at the Samsung's screen, run `remote.py shot` and open the PNG with
the Read tool.

## TVShot (on-TV screenshot service)

- Code: `tvshot/TVShot/App.cs` (single file, Tizen.NET service app, HTTP on port 18765).
- Build + install + restart: `.venv/bin/python tvshot/deploy.py` (needs the .NET SDK and the TV in Developer
  Mode with this Mac's IP). Check with `curl http://<tv-ip>:18765/ping`.
- Capture calls are private Samsung APIs found by reverse engineering. Native structs are larger than they look:
  always pass oversized, zeroed unmanaged buffers (see `Capture.Grab`), never `ref` small C# structs.
- `secvideo_api_capture_screen` returns at most 720x576 (kernel limit). Native resolution only comes from
  `vmain_crop` tiles of the video plane (`shot.py: screenshot_hd`). Coordinates are in the video's source
  resolution, which must be measured (`detect_source`), not guessed.
- Experimental endpoints `/cap2` and `/dbg` are research leftovers; keep anything that reads the TV filesystem
  out of the shipped app.

## Android TV (`atv.py`)

- `android_tv.py` is the client (Android TV Remote protocol v2 via `androidtvremote2`, ports 6466/6467) and
  `atv.py` its thin CLI. The library is pinned to 0.0.13, the last release for Python 3.9; it has no text input.
- Pairing shows a code on the TV, and the start and finish of pairing must share one connection. Run
  `atv.py pair <ip> --code-file <scratchpad file>` in the background, ask the user for the code, then write it to
  that file.
- The TV has ADB closed, so there are no screenshots; `info` (`current_app`) is the only view of the screen.
- Tested so far: `pair`, `info`, `volume`. Record what `key`, `launch` and `on`/`off` do on this TV in the
  README's Android TV section once they have been used.

## Conventions

- Keep `remote.py` a thin CLI over `samsung_tv.py`, `youtube_cast.py` and `tvshot/shot.py`, and `atv.py` one
  over `android_tv.py`.
- When something doesn't work on this firmware, record it in README "Quirks" or "What was tried" so nobody
  retries it.
- Python 3.9 compatible (`from __future__ import annotations`, no `match`).
