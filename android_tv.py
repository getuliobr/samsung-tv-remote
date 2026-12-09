"""Control an Android TV / Google TV over the LAN with the Android TV Remote protocol v2.

The TV listens on 6467 (pairing) and 6466 (commands), both TLS with a client certificate. Pairing shows a
6-character code on the TV; after that the certificate in `atv_cert/` is the credential (keep it private).

    from android_tv import from_config
    with from_config() as tv:
        print(tv.status())
        tv.keys("HOME")
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Awaitable, Callable

from androidtvremote2 import AndroidTVRemote, CannotConnect, ConnectionClosed, InvalidAuth

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "atv_config.json"
CERT_DIR = HERE / "atv_cert"
CERT = CERT_DIR / "cert.pem"
KEY = CERT_DIR / "key.pem"
CLIENT_NAME = "my-remote"

# App links for `launch`. Anything else: pass a URL, a deep link or an Android package name
# (sent as market://launch?id=<package>).
APP_LINKS = {
    "youtube": "https://www.youtube.com",
    "netflix": "https://www.netflix.com/title",
    "prime": "https://app.primevideo.com",
    "disney": "https://www.disneyplus.com",
    "max": "https://play.max.com",
    "globoplay": "market://launch?id=com.globo.globotv",
    "spotify": "market://launch?id=com.spotify.tv.android",
    "twitch": "market://launch?id=tv.twitch.android.app",
    "playstore": "market://launch?id=com.android.vending",
}


def load_config() -> dict:
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def save_config(cfg: dict) -> None:
    CONFIG.write_text(json.dumps(cfg, indent=2))
    os.chmod(CONFIG, 0o600)


def app_link(name: str) -> str:
    if name.lower() in APP_LINKS:
        return APP_LINKS[name.lower()]
    if "://" in name:
        return name
    return f"market://launch?id={name}"


def key_name(key: str) -> str:
    key = key.upper()
    return key if key.startswith("KEYCODE_") else "KEYCODE_" + key


async def async_pair(host: str, get_code: Callable[[], Awaitable[str]], tries: int = 3) -> dict:
    """Pair with the TV. `get_code` is awaited once per attempt, after a code appears on screen."""
    CERT_DIR.mkdir(mode=0o700, exist_ok=True)
    remote = AndroidTVRemote(CLIENT_NAME, str(CERT), str(KEY), host)
    if await remote.async_generate_cert_if_missing():
        os.chmod(KEY, 0o600)
    name, mac = await remote.async_get_name_and_mac()
    for attempt in range(1, tries + 1):
        await remote.async_start_pairing()
        print(f"Pairing with {name}: type the code shown on the TV.", flush=True)
        code = (await get_code()).strip().upper()
        try:
            await remote.async_finish_pairing(code)
        except (InvalidAuth, ConnectionClosed) as exc:
            print(f"Pairing failed ({exc or type(exc).__name__}); attempt {attempt}/{tries}.", flush=True)
            remote.disconnect()
            continue
        cfg = {"host": host, "name": name, "mac": mac}
        save_config(cfg)
        return cfg
    raise InvalidAuth(f"pairing failed {tries} times")


class AndroidTV:
    """One connection to the TV. Use as a context manager; it runs its own event loop."""

    def __init__(self, host: str):
        self.host = host
        self._loop = asyncio.new_event_loop()
        self._remote: AndroidTVRemote | None = None

    def _run(self, coro):
        return self._loop.run_until_complete(coro)

    def connect(self, settle: float = 1.0) -> None:
        async def go():
            self._remote = AndroidTVRemote(CLIENT_NAME, str(CERT), str(KEY), self.host, loop=self._loop)
            await self._remote.async_connect()
            # Volume and the foreground app arrive in messages right after the handshake.
            end = time.monotonic() + settle
            while time.monotonic() < end and not (self._remote.volume_info and self._remote.current_app):
                await asyncio.sleep(0.05)
        try:
            self._run(go())
        except InvalidAuth as exc:
            raise SystemExit("The TV rejected our certificate: run `atv.py pair <ip>` again.") from exc
        except CannotConnect as exc:
            raise SystemExit(f"Can't reach the TV at {self.host}:6466 (off, or not on the network?)") from exc

    def close(self) -> None:
        if self._remote:
            self._remote.disconnect()
            self._remote = None
        self._run(asyncio.sleep(0.1))  # let the TLS close go out
        pending = asyncio.all_tasks(self._loop)  # the library's idle-disconnect timer
        for task in pending:
            task.cancel()
        self._run(asyncio.gather(*pending, return_exceptions=True))
        self._loop.close()

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc):
        self.close()

    def _wait(self, seconds: float) -> None:
        self._run(asyncio.sleep(seconds))

    # --- state ---------------------------------------------------------------------------------------

    def status(self) -> dict:
        r = self._remote
        return {"host": self.host, "is_on": r.is_on, "current_app": r.current_app or None,
                "volume": r.volume_info or None, "device": r.device_info or None}

    @property
    def is_on(self) -> bool:
        return bool(self._remote.is_on)

    def volume(self) -> dict:
        return dict(self._remote.volume_info or {})

    # --- commands ------------------------------------------------------------------------------------

    def keys(self, *names: str, delay: float = 0.15) -> None:
        for name in names:
            self._remote.send_key_command(key_name(name))
            self._wait(delay)

    def hold(self, name: str, seconds: float) -> None:
        self._remote.send_key_command(key_name(name), "START_LONG")
        self._wait(seconds)
        self._remote.send_key_command(key_name(name), "END_LONG")
        self._wait(0.1)

    def launch(self, name_or_link: str) -> str:
        link = app_link(name_or_link)
        self._remote.send_launch_app_command(link)
        self._wait(0.3)
        return link

    def set_volume(self, level: int, timeout: float = 15.0) -> dict:
        """Step VOLUME_UP/DOWN until the TV reports `level` (the protocol has no absolute volume)."""
        cur = self.volume()
        if not cur:
            raise RuntimeError("the TV did not report its volume")
        if not 0 <= level <= cur["max"]:
            raise ValueError(f"volume must be 0..{cur['max']}")
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            cur = self.volume()
            if cur["level"] == level:
                return cur
            self._remote.send_key_command("KEYCODE_VOLUME_UP" if cur["level"] < level else "KEYCODE_VOLUME_DOWN")
            self._wait(0.25)
        return self.volume()

    def power(self, on: bool) -> bool:
        """Turn the screen on or off. POWER is a toggle, so it is only sent when the state differs."""
        if self.is_on == on:
            return False
        self._remote.send_key_command("KEYCODE_POWER")
        self._wait(0.3)
        return True


def from_config() -> AndroidTV:
    cfg = load_config()
    if not cfg.get("host") or not CERT.exists():
        raise SystemExit("Not paired yet: run `atv.py pair <tv-ip>`.")
    return AndroidTV(cfg["host"])
