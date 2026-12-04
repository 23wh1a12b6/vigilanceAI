from __future__ import annotations

import threading
import time
from collections.abc import Callable


WEAPON_LABELS = {
    "gun": "gun",
    "firearm": "firearm",
    "handgun": "handgun",
    "pistol": "pistol",
    "revolver": "revolver",
    "rifle": "rifle",
    "shotgun": "shotgun",
    "knife": "knife",
    "dagger": "dagger",
    "sword": "sword",
    "blade": "blade",
}


def canonical_weapon_label(label: str) -> str | None:
    cleaned = "".join(character for character in label.casefold() if character.isalnum())
    return WEAPON_LABELS.get(cleaned)


def severity_for_category(category: str) -> str:
    normalized = category.casefold()
    if normalized.startswith("weapon:"):
        return "critical"
    if normalized == "restricted_zone_intrusion":
        return "high"
    if normalized == "loitering":
        return "medium"
    return "low"


class AlertCooldown:
    def __init__(self, seconds: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.seconds = seconds
        self.clock = clock
        self._last_emitted: dict[str, float] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self.clock()
        with self._lock:
            last = self._last_emitted.get(key)
            if last is not None and now - last < self.seconds:
                return False
            self._last_emitted[key] = now
            cutoff = now - self.seconds * 2
            self._last_emitted = {item: at for item, at in self._last_emitted.items() if at >= cutoff}
            return True

    def forget(self, key: str) -> None:
        with self._lock:
            self._last_emitted.pop(key, None)
