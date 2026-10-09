"""The OpenSong agent: run one on every host that should share the earbuds."""

from __future__ import annotations

import logging
import sys
import threading
import time

from .. import activity as activity_mod
from .. import audio as audio_mod
from ..activity import Activity
from ..config import Config, DeviceConfig
from .coordinator import Connect, Coordinator, Disconnect, Notify, Send
from .net import Multicast

log = logging.getLogger(__name__)


class Agent:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.audio = audio_mod.controller()
        if cfg.mic_ignore is not None and sys.platform == "win32":
            from ..activity.windows import WindowsActivity

            self.activity = WindowsActivity(tuple(cfg.mic_ignore))
        else:
            self.activity = activity_mod.monitor()
        self.net = Multicast(bytes.fromhex(cfg.key))
        self.devices = {d.address: d for d in cfg.devices}
        self.coordinator = Coordinator(
            host=cfg.host,
            devices=[d.address for d in cfg.devices if d.mode == "handoff"],
            claim_timeout=cfg.claim_timeout,
        )
        self._connected: dict[str, bool] = {}
        self._last_activity = Activity.IDLE
        self._unlocking: set[str] = set()

    def run(self) -> None:
        log.info("agent %s watching %s", self.cfg.host, ", ".join(self.devices) or "nothing")
        failures = 0
        try:
            while True:
                try:
                    self.step()
                    failures = 0
                except Exception:
                    # A device vanishing mid-poll or a transient OS error must not
                    # stop the agent; back off a little while it keeps failing.
                    failures += 1
                    log.exception("agent step failed (%d in a row)", failures)
                time.sleep(self.cfg.poll_interval * min(failures + 1, 10))
        finally:
            self.net.close()

    def step(self) -> None:
        self._poll_connections()
        current = self.activity.current()
        if current != self._last_activity:
            log.info("activity: %s -> %s", self._last_activity.name, current.name)
        actions = self.coordinator.on_activity(current)
        if current > self._last_activity:
            self._wake_multipoint_devices()
        self._last_activity = current
        for msg in self.net.receive():
            log.debug("recv %s", msg)
            actions += self.coordinator.on_message(msg)
        actions += self.coordinator.tick()
        for action in actions:
            self._execute(action)

    def _poll_connections(self) -> None:
        if hasattr(self.audio, "connected_addresses"):
            live = self.audio.connected_addresses()  # one enumeration for every device
            states = {address: address in live for address in self.devices}
        else:
            states = {address: self.audio.is_connected(address) for address in self.devices}
        for address, dev in self.devices.items():
            now = states[address]
            if now == self._connected.get(address):
                continue
            self._connected[address] = now
            log.info("%s %s", dev.name or address, "connected" if now else "disconnected")
            self.coordinator.on_connection(address, now)
            if now and dev.galaxy_unlock:
                self._unlock_async(dev)

    def _wake_multipoint_devices(self) -> None:
        for address, dev in self.devices.items():
            if dev.mode == "multipoint" and not self._connected.get(address):
                self._execute(Connect(address))

    def _execute(self, action) -> None:
        try:
            if isinstance(action, Send):
                log.info("send %s %s", action.message.kind.value, action.message.device)
                self.net.send(action.message)
            elif isinstance(action, Connect):
                log.info("connecting %s", action.device)
                self.audio.connect(action.device)
            elif isinstance(action, Disconnect):
                log.info("releasing %s", action.device)
                self.audio.disconnect(action.device)
            elif isinstance(action, Notify):
                log.info("%s", action.text)
        except Exception:
            log.exception("action %s failed", action)

    def _unlock_async(self, dev: DeviceConfig) -> None:
        if dev.address in self._unlocking:
            return
        self._unlocking.add(dev.address)

        def work():
            from ..galaxy import unlock_multipoint

            try:
                # Let the buds finish bringing up A2DP/HFP before opening SMEP.
                time.sleep(3)
                result = unlock_multipoint(dev.address)
                log.info("multipoint unlock on %s: asVer=%s", dev.name or dev.address, result.reported_as_ver)
            except Exception as e:
                log.warning("multipoint unlock on %s failed: %s", dev.address, e)
            finally:
                self._unlocking.discard(dev.address)

        threading.Thread(target=work, daemon=True).start()

