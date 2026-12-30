"""Directional crossing events with bounded per-track memory."""

from collections import Counter
from dataclasses import dataclass


@dataclass
class Side:
    stable: int = 0
    candidate: int = 0
    streak: int = 0
    last: int = 0


class Crossings:
    """Track bottom-center anchors. Confirm both sides before emitting an event."""

    def __init__(self, axis="vertical", position=0.5):
        if axis not in ("vertical", "horizontal") or not 0.02 < position < 0.98:
            raise ValueError("Choose a vertical or horizontal line between 2% and 98%.")
        self.axis = axis
        self.position = position
        self.tracks = {}
        self.totals = Counter()

    def update(self, frame, objects, shape):
        height, width = shape[:2]
        events = []
        self.tracks = {k: v for k, v in self.tracks.items() if frame - v.last <= 30}
        for item in objects:
            tid = item.get("track_id")
            if tid is None:
                continue
            x1, _, x2, y2 = item["xyxy"]
            vertical = self.axis == "vertical"
            delta = (
                (x1 + x2) / (2 * width) if vertical else y2 / height
            ) - self.position
            state = self.tracks.setdefault(tid, Side())
            if frame - state.last != 1:
                state.streak = 0
            state.last = frame
            if abs(delta) < 0.015:
                state.streak = 0
                continue
            side = 1 if delta > 0 else -1
            state.streak = state.streak + 1 if side == state.candidate else 1
            state.candidate = side
            if state.streak < 2 or side == state.stable:
                continue
            if state.stable:
                direction = (
                    ("right" if side > 0 else "left")
                    if vertical
                    else ("down" if side > 0 else "up")
                )
                self.totals[direction] += 1
                events.append(
                    {
                        "frame": frame,
                        "track_id": tid,
                        "label": item["label"],
                        "direction": direction,
                    }
                )
            state.stable = side
        return events
