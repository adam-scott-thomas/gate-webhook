"""Gate event detection — compares snapshots to find changes.

Events are detected by polling gate-server and comparing the current
state to the previous state. This is pull-based (no server modification
required) so it works with any gate-server implementation.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field


@dataclass
class GateEvent:
    """A detected Gate state change."""
    event_type: str
    timestamp: float
    mode: float
    mode_zone: str
    detail: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "event": self.event_type,
            "timestamp": self.timestamp,
            "iso_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.timestamp)),
            "mode": self.mode,
            "mode_zone": self.mode_zone,
            **self.detail,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict())


@dataclass
class GateSnapshot:
    """Point-in-time state of the gate."""
    mode: float = 0.0
    mode_zone: str = "normal"
    visible: list[str] = field(default_factory=list)
    suppressed: list[str] = field(default_factory=list)
    timestamp: float = 0.0


def _zone(mode: float) -> str:
    if mode <= 0.35:
        return "normal"
    if mode <= 0.65:
        return "elevated"
    return "crisis"


def detect_events(prev: GateSnapshot | None, curr: GateSnapshot) -> list[GateEvent]:
    """Compare two snapshots and return detected events."""
    if prev is None:
        return []

    events: list[GateEvent] = []
    now = curr.timestamp or time.time()

    # Zone change
    if prev.mode_zone != curr.mode_zone:
        events.append(GateEvent(
            event_type="mode_zone_change",
            timestamp=now,
            mode=curr.mode,
            mode_zone=curr.mode_zone,
            detail={
                "previous_zone": prev.mode_zone,
                "previous_mode": prev.mode,
                "direction": "escalation" if curr.mode > prev.mode else "de-escalation",
            },
        ))

    # Newly suppressed tools
    prev_suppressed = set(prev.suppressed)
    curr_suppressed = set(curr.suppressed)
    newly_suppressed = curr_suppressed - prev_suppressed
    for tool in sorted(newly_suppressed):
        events.append(GateEvent(
            event_type="tool_suppressed",
            timestamp=now,
            mode=curr.mode,
            mode_zone=curr.mode_zone,
            detail={"tool_name": tool},
        ))

    # Newly restored tools
    newly_restored = prev_suppressed - curr_suppressed
    for tool in sorted(newly_restored):
        events.append(GateEvent(
            event_type="tool_restored",
            timestamp=now,
            mode=curr.mode,
            mode_zone=curr.mode_zone,
            detail={"tool_name": tool},
        ))

    return events


def snapshot_from_filter(filter_response: dict, mode: float) -> GateSnapshot:
    """Build a snapshot from a gate-server filter response."""
    visible = [t.get("name", "") for t in filter_response.get("visible", [])]
    suppressed = [t.get("name", "") for t in filter_response.get("suppressed", [])]
    zone = filter_response.get("mode_zone", _zone(mode))
    return GateSnapshot(
        mode=mode,
        mode_zone=zone,
        visible=visible,
        suppressed=suppressed,
        timestamp=time.time(),
    )
