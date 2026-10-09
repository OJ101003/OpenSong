"""Windows activity detection.

* Media: any Global System Media Transport Controls session that is playing
  (browsers, Spotify, media players all publish one).
* Call: any app currently holding the microphone, read from the privacy
  "ConsentStore", where an in-use app has ``LastUsedTimeStop == 0``.
"""

from __future__ import annotations

import asyncio
import logging
import winreg

from . import Activity

log = logging.getLogger(__name__)

_MIC_KEY = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"

# Apps that hold the microphone permanently (virtual mics, voice effects).
DEFAULT_MIC_IGNORE = ("nvidia broadcast", "nvidia rtx voice", "voicemeeter", "krisp")


class WindowsActivity:
    def __init__(self, mic_ignore: tuple[str, ...] = DEFAULT_MIC_IGNORE):
        self.mic_ignore = tuple(x.lower() for x in mic_ignore)

    def current(self) -> Activity:
        if self.mic_in_use():
            return Activity.CALL
        if self.media_playing():
            return Activity.MEDIA
        return Activity.IDLE

    def media_playing(self) -> bool:
        try:
            return asyncio.run(self._media_playing())
        except OSError as e:
            log.debug("media session query failed: %s", e)
            return False

    async def _media_playing(self) -> bool:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
        )

        manager = await Manager.request_async()
        return any(s.get_playback_info().playback_status == Status.PLAYING for s in manager.get_sessions())

    def mic_users(self) -> list[str]:
        """Apps holding the microphone right now, minus the ignore list."""
        return [name for name, key in _consent_keys(_MIC_KEY)
                if _in_use(key) and not any(x in name.lower() for x in self.mic_ignore)]

    def mic_in_use(self) -> bool:
        return bool(self.mic_users())


def _consent_keys(path: str):
    """Yield ``(app name, key)`` for every app, including NonPackaged (Win32) ones."""
    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
    except OSError:
        return
    with root:
        for name in _subkeys(root):
            with winreg.OpenKey(root, name) as app:
                if name == "NonPackaged":
                    for exe in _subkeys(app):
                        with winreg.OpenKey(app, exe) as k:
                            yield exe.replace("#", "\\"), k
                else:
                    yield name, app


def _subkeys(key):
    i = 0
    while True:
        try:
            yield winreg.EnumKey(key, i)
        except OSError:
            return
        i += 1


def _in_use(key) -> bool:
    try:
        start, _ = winreg.QueryValueEx(key, "LastUsedTimeStart")
        stop, _ = winreg.QueryValueEx(key, "LastUsedTimeStop")
    except OSError:
        return False
    return bool(start) and stop == 0
