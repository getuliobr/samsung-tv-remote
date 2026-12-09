#!/usr/bin/env python3
"""Command-line remote for an Android TV / Google TV (Android TV Remote protocol v2).

  python atv.py pair <tv-ip> [--code-file F]   # first time: type the code shown on the TV
  python atv.py info                           # power, app on screen, volume, model
  python atv.py key HOME DPAD_DOWN DPAD_CENTER # any KEYCODE_* name, prefix optional
  python atv.py hold BACK 2                    # hold a key for N seconds
  python atv.py volume [N]                     # read, or step to an exact level
  python atv.py launch netflix                 # app name from APP_LINKS, a URL, or a package name
  python atv.py apps                           # the app names `launch` knows
  python atv.py off | on                       # screen power (only sent if the state differs)
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

import android_tv
from android_tv import APP_LINKS, async_pair, from_config


def _code_from_file(path: Path, timeout: float = 600):
    """Wait for a code written to `path` (for non-interactive pairing), then remove the file."""
    async def get():
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if path.exists() and path.read_text().strip():
                code = path.read_text()
                path.unlink()
                return code
            await asyncio.sleep(0.5)
        raise SystemExit(f"No code in {path} after {timeout:.0f}s.")
    return get


async def _code_from_stdin():
    return await asyncio.get_running_loop().run_in_executor(None, input, "Code: ")


def main(argv):
    if not argv:
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]

    if cmd == "pair":
        if "--code-file" in args:
            i = args.index("--code-file")
            get_code = _code_from_file(Path(args[i + 1]))
            args = args[:i] + args[i + 2:]
        else:
            get_code = _code_from_stdin
        host = args[0] if args else android_tv.load_config().get("host")
        if not host:
            raise SystemExit("Usage: atv.py pair <tv-ip>")
        cfg = asyncio.run(async_pair(host, get_code))
        print(f"Paired with {cfg['name']} at {cfg['host']}. Saved to atv_config.json and atv_cert/.")
        return
    if cmd == "apps":
        for name, link in APP_LINKS.items():
            print(f"{name:<12} {link}")
        return

    with from_config() as tv:
        if cmd == "info":
            print(json.dumps(tv.status(), indent=2))
        elif cmd == "key":
            tv.keys(*args)
        elif cmd == "hold":
            tv.hold(args[0], float(args[1]))
        elif cmd == "volume":
            v = tv.set_volume(int(args[0])) if args else tv.volume()
            print(f"volume {v.get('level')}/{v.get('max')}{' (muted)' if v.get('muted') else ''}")
        elif cmd == "launch":
            if len(args) != 1:
                raise SystemExit("Usage: atv.py launch <app name | URL | package>")
            print(f"Launched {tv.launch(args[0])}")
        elif cmd in ("on", "off"):
            sent = tv.power(cmd == "on")
            print(f"Screen {'turned ' + cmd if sent else 'already ' + cmd}.")
        else:
            raise SystemExit(f"Unknown command: {cmd}")


if __name__ == "__main__":
    main(sys.argv[1:])
