"""Compliance bridge — feeds webhook events into gate-compliance's AuditStore.

When gate-webhook detects a state change (zone transition, tool suppression,
tool restoration), this bridge records it in the compliance audit trail.

This closes the loop: gate-server -> gate-webhook (detect) -> gate-compliance (record).

Usage:
    from gate_webhook.watcher import GateWatcher
    from gate_webhook.compliance_bridge import ComplianceBridge

    watcher = GateWatcher(server_url="http://localhost:8900/api/v1")
    bridge = ComplianceBridge(db_path="audit.db")
    watcher.dispatcher.on_deliver = bridge.on_delivery  # log deliveries too

    # Register bridge as event handler
    watcher.add_webhook = bridge.record_event  # or wire via dispatcher callback

Requires: gate-compliance installed (pip install gate-compliance)
"""
from __future__ import annotations

from typing import Any

from gate_webhook.events import GateEvent


class ComplianceBridge:
    """Records gate-webhook events in gate-compliance's AuditStore."""

    def __init__(self, db_path: str = "gate_audit.db", context_id: str = "gate-webhook"):
        self._db_path = db_path
        self._context_id = context_id
        self._store = None
        self._available = False
        self._init_store()

    def _init_store(self) -> None:
        try:
            from gate_compliance.store import AuditStore
            self._store = AuditStore(self._db_path)
            self._available = True
        except ImportError:
            self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def record_event(self, event: GateEvent) -> bool:
        """Record a webhook event in the compliance audit trail.

        Maps gate-webhook event types to gate-compliance event types:
          - mode_zone_change -> filter event (mode transition)
          - tool_suppressed -> suppress event
          - tool_restored -> filter event (tool became visible)

        Returns True if recorded, False if gate-compliance unavailable.
        """
        if not self._available or self._store is None:
            return False

        if event.event_type == "mode_zone_change":
            self._store.record_filter(
                mode=event.mode,
                visible_count=0,  # not available from webhook event
                suppressed_count=0,
                context_id=self._context_id,
                visible_names=[],
                suppressed_names=[],
            )
            # Also record as detail-rich envelope event for the transition
            self._store.record_envelope(
                event_type="webhook_zone_change",
                tool_name="",
                mode=event.mode,
                context_id=self._context_id,
                detail={
                    "previous_zone": event.detail.get("previous_zone", ""),
                    "direction": event.detail.get("direction", ""),
                    "previous_mode": event.detail.get("previous_mode", 0.0),
                },
            )
            return True

        elif event.event_type == "tool_suppressed":
            self._store.record_suppression(
                tool_name=event.detail.get("tool_name", ""),
                execution_class="",  # not available from webhook event
                mode=event.mode,
                context_id=self._context_id,
            )
            return True

        elif event.event_type == "tool_restored":
            self._store.record_envelope(
                event_type="webhook_tool_restored",
                tool_name=event.detail.get("tool_name", ""),
                mode=event.mode,
                context_id=self._context_id,
                detail={"restored": True},
            )
            return True

        return False

    def record_events(self, events: list[GateEvent]) -> int:
        """Record multiple events. Returns count of successfully recorded."""
        return sum(1 for e in events if self.record_event(e))
