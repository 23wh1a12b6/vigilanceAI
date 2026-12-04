from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from app.services.loitering_detection import PersonTracker


@dataclass
class LiveTrackingSession:
    tracker: PersonTracker
    started_at: float
    last_seen: float
    width: int
    height: int


class LiveTrackerRegistry:
    def __init__(self, *, clock=time.monotonic, session_ttl_seconds: float = 300, stale_after_seconds: float = 15, maximum_sessions: int = 1000) -> None:
        self.clock = clock
        self.session_ttl_seconds = session_ttl_seconds
        self.stale_after_seconds = stale_after_seconds
        self.maximum_sessions = maximum_sessions
        self._sessions: dict[str, LiveTrackingSession] = {}
        self._lock = threading.Lock()

    def get(self, user_id: str, camera_id: str, width: int, height: int) -> tuple[PersonTracker, float]:
        now = self.clock()
        key = f"{user_id}:{camera_id}"
        with self._lock:
            self._sessions = {
                session_key: session
                for session_key, session in self._sessions.items()
                if now - session.last_seen <= self.session_ttl_seconds
            }
            state = self._sessions.get(key)
            if state is None or state.width != width or state.height != height:
                state = LiveTrackingSession(
                    tracker=PersonTracker(width, height, stale_after_seconds=self.stale_after_seconds),
                    started_at=now,
                    last_seen=now,
                    width=width,
                    height=height,
                )
                self._sessions[key] = state
            state.last_seen = now
            if len(self._sessions) > self.maximum_sessions:
                oldest = sorted(self._sessions, key=lambda session_key: self._sessions[session_key].last_seen)
                for session_key in oldest[: len(self._sessions) - self.maximum_sessions]:
                    self._sessions.pop(session_key, None)
            return state.tracker, now - state.started_at


_live_trackers = LiveTrackerRegistry()


def get_live_tracker(user_id: str, camera_id: str, width: int, height: int) -> tuple[PersonTracker, float]:
    return _live_trackers.get(user_id, camera_id, width, height)
