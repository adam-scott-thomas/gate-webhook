"""Tests for the compliance bridge — gate-webhook -> gate-compliance wiring."""
import time

import pytest

from gate_webhook.events import GateEvent
from gate_webhook.compliance_bridge import ComplianceBridge


@pytest.fixture
def bridge(tmp_path):
    return ComplianceBridge(db_path=str(tmp_path / "bridge_test.db"), context_id="bridge-test")


def test_bridge_available(bridge):
    """Bridge should detect gate-compliance is installed."""
    assert bridge.available is True


def test_record_zone_change(bridge):
    event = GateEvent(
        event_type="mode_zone_change",
        timestamp=time.time(),
        mode=0.8,
        mode_zone="crisis",
        detail={"previous_zone": "elevated", "direction": "escalation", "previous_mode": 0.5},
    )
    assert bridge.record_event(event) is True
    # Should have recorded a filter + a zone_change detail event
    assert bridge._store.count() == 2


def test_record_tool_suppressed(bridge):
    event = GateEvent(
        event_type="tool_suppressed",
        timestamp=time.time(),
        mode=0.5,
        mode_zone="elevated",
        detail={"tool_name": "deploy"},
    )
    assert bridge.record_event(event) is True
    records = bridge._store.query(event_type="suppress")
    assert len(records) == 1
    assert records[0].tool_name == "deploy"


def test_record_tool_restored(bridge):
    event = GateEvent(
        event_type="tool_restored",
        timestamp=time.time(),
        mode=0.1,
        mode_zone="normal",
        detail={"tool_name": "deploy"},
    )
    assert bridge.record_event(event) is True
    records = bridge._store.query(event_type="webhook_tool_restored")
    assert len(records) == 1
    assert records[0].tool_name == "deploy"


def test_record_unknown_event_type(bridge):
    event = GateEvent("unknown_type", time.time(), 0.5, "elevated")
    assert bridge.record_event(event) is False


def test_record_events_bulk(bridge):
    events = [
        GateEvent("mode_zone_change", time.time(), 0.8, "crisis",
                  {"previous_zone": "normal", "direction": "escalation", "previous_mode": 0.1}),
        GateEvent("tool_suppressed", time.time(), 0.8, "crisis", {"tool_name": "deploy"}),
        GateEvent("tool_suppressed", time.time(), 0.8, "crisis", {"tool_name": "write_file"}),
    ]
    count = bridge.record_events(events)
    assert count == 3
    assert bridge._store.count() == 4  # zone_change = 2 records + 2 suppressions


def test_context_id_propagates(bridge):
    event = GateEvent("tool_suppressed", time.time(), 0.5, "elevated", {"tool_name": "x"})
    bridge.record_event(event)
    records = bridge._store.query(context_id="bridge-test")
    assert len(records) == 1


def test_full_escalation_through_bridge(bridge):
    """Full escalation sequence recorded through the bridge."""
    from gate_webhook.events import GateSnapshot, detect_events

    def _snap(mode, zone, visible, suppressed):
        return GateSnapshot(mode=mode, mode_zone=zone, visible=visible,
                           suppressed=suppressed, timestamp=time.time())

    s1 = _snap(0.1, "normal", ["read", "deploy", "write"], [])
    s2 = _snap(0.5, "elevated", ["read", "write"], ["deploy"])
    s3 = _snap(0.8, "crisis", ["read"], ["deploy", "write"])
    s4 = _snap(0.1, "normal", ["read", "deploy", "write"], [])

    all_events = []
    for prev, curr in [(s1, s2), (s2, s3), (s3, s4)]:
        all_events.extend(detect_events(prev, curr))

    count = bridge.record_events(all_events)
    assert count == len(all_events)
    assert bridge._store.count() > 0
