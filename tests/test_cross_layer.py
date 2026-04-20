"""Cross-layer integration tests — gate-webhook consuming gate-core events.

Proves gate-webhook correctly detects state changes from real gate-core
filter operations, not just synthetic snapshots.
"""
import time

import pytest

from gate_webhook.events import (
    GateEvent, GateSnapshot, detect_events, snapshot_from_filter, _zone,
)
from gate_webhook.dispatcher import WebhookDispatcher, WebhookTarget, DeliveryResult


# --- Build snapshots from real gate-core output ---


def _gate_snapshot(mode: float) -> GateSnapshot:
    """Build a snapshot from a real gate-core filter at the given mode."""
    from maelstrom_gate import Gate, Tool

    gate = Gate()
    gate.add_tools([
        Tool("read_file", execution_class="read_only"),
        Tool("search", execution_class="read_only"),
        Tool("explain", execution_class="advisory"),
        Tool("write_file", execution_class="state_mutation"),
        Tool("send_slack", execution_class="external_action"),
        Tool("deploy", execution_class="high_impact"),
    ])
    result = gate.filter(mode)
    return GateSnapshot(
        mode=result.mode,
        mode_zone=result.mode_status,
        visible=[t.name for t in result.visible],
        suppressed=[t.name for t in result.suppressed],
        timestamp=time.time(),
    )


def test_real_calm_to_elevated():
    """Escalation from calm to elevated should detect zone change + suppression."""
    s1 = _gate_snapshot(0.1)
    s2 = _gate_snapshot(0.5)
    events = detect_events(s1, s2)

    types = {e.event_type for e in events}
    assert "mode_zone_change" in types
    assert "tool_suppressed" in types

    zone_event = next(e for e in events if e.event_type == "mode_zone_change")
    assert zone_event.detail["previous_zone"] == "normal"
    assert zone_event.mode_zone == "elevated"
    assert zone_event.detail["direction"] == "escalation"


def test_real_elevated_to_crisis():
    """Escalation to crisis should suppress additional tools."""
    s1 = _gate_snapshot(0.5)
    s2 = _gate_snapshot(0.8)
    events = detect_events(s1, s2)

    types = {e.event_type for e in events}
    assert "mode_zone_change" in types
    assert "tool_suppressed" in types

    suppressed_tools = {e.detail["tool_name"] for e in events if e.event_type == "tool_suppressed"}
    assert "write_file" in suppressed_tools
    assert "send_slack" in suppressed_tools


def test_real_crisis_to_calm():
    """De-escalation should restore tools."""
    s1 = _gate_snapshot(0.8)
    s2 = _gate_snapshot(0.1)
    events = detect_events(s1, s2)

    types = {e.event_type for e in events}
    assert "mode_zone_change" in types
    assert "tool_restored" in types

    zone_event = next(e for e in events if e.event_type == "mode_zone_change")
    assert zone_event.detail["direction"] == "de-escalation"

    restored = {e.detail["tool_name"] for e in events if e.event_type == "tool_restored"}
    assert "deploy" in restored


def test_real_no_change():
    """Same mode twice should produce no events."""
    s1 = _gate_snapshot(0.5)
    s2 = _gate_snapshot(0.5)
    events = detect_events(s1, s2)
    assert events == []


def test_real_full_escalation_sequence():
    """Full sequence: calm -> elevated -> crisis -> calm."""
    snapshots = [_gate_snapshot(m) for m in [0.1, 0.5, 0.8, 0.1]]
    all_events = []
    for i in range(1, len(snapshots)):
        all_events.extend(detect_events(snapshots[i-1], snapshots[i]))

    types = [e.event_type for e in all_events]
    assert types.count("mode_zone_change") == 3
    assert "tool_suppressed" in types
    assert "tool_restored" in types


# --- Dispatcher with event filtering ---


def test_dispatcher_event_filter():
    """Targets with event filters should only receive matching events."""
    d = WebhookDispatcher()
    d.add_target("http://fake:1/crisis-only", events=["mode_zone_change"])
    d.add_target("http://fake:2/all-events")

    event = GateEvent("tool_suppressed", time.time(), 0.5, "elevated", {"tool_name": "deploy"})

    # Don't actually send — just verify matching logic
    matching = [t for t in d.targets if not t.events or event.event_type in t.events]
    assert len(matching) == 1
    assert matching[0].url == "http://fake:2/all-events"


def test_dispatcher_delivery_log():
    """Delivery results should be logged even on failure."""
    d = WebhookDispatcher()
    d.add_target("http://localhost:1/nonexistent", events=[])

    event = GateEvent("mode_zone_change", time.time(), 0.8, "crisis")
    results = d.dispatch(event)

    assert len(results) == 1
    assert results[0].success is False
    assert d.failure_count == 1
    assert d.success_count == 0


def test_event_serialization():
    """Events should serialize to valid JSON."""
    import json
    event = GateEvent(
        "mode_zone_change", time.time(), 0.8, "crisis",
        {"previous_zone": "elevated", "direction": "escalation"},
    )
    data = json.loads(event.to_json())
    assert data["event"] == "mode_zone_change"
    assert data["mode_zone"] == "crisis"
    assert data["direction"] == "escalation"
    assert "iso_time" in data


def test_snapshot_from_filter_response():
    """snapshot_from_filter should parse gate-server response format."""
    response = {
        "visible": [{"name": "read"}, {"name": "explain"}],
        "suppressed": [{"name": "deploy"}],
        "mode_zone": "elevated",
    }
    snap = snapshot_from_filter(response, 0.5)
    assert snap.mode == 0.5
    assert snap.mode_zone == "elevated"
    assert "read" in snap.visible
    assert "deploy" in snap.suppressed
