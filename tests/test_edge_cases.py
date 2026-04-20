"""Edge case and failure injection tests for gate-webhook."""

import json
import threading
import time
import unittest
from http.server import HTTPServer, BaseHTTPRequestHandler

from gate_webhook.events import GateSnapshot, GateEvent, detect_events, snapshot_from_filter, _zone
from gate_webhook.dispatcher import WebhookDispatcher
from gate_webhook.watcher import GateWatcher


# --- Slow/broken webhook target ---

_slow_received = []


class SlowWebhookHandler(BaseHTTPRequestHandler):
    """Webhook that takes 3 seconds to respond."""
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length > 0 else {}
        _slow_received.append(body)
        time.sleep(0.5)  # simulate slow consumer
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args): pass


class ErrorWebhookHandler(BaseHTTPRequestHandler):
    """Webhook that always returns 500."""
    def do_POST(self):
        self.send_response(500)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args): pass


SLOW_PORT = 18096
ERROR_PORT = 18097


def setUpModule():
    global _slow_server, _error_server
    _slow_server = HTTPServer(("127.0.0.1", SLOW_PORT), SlowWebhookHandler)
    _error_server = HTTPServer(("127.0.0.1", ERROR_PORT), ErrorWebhookHandler)
    threading.Thread(target=_slow_server.serve_forever, daemon=True).start()
    threading.Thread(target=_error_server.serve_forever, daemon=True).start()
    time.sleep(0.2)


def tearDownModule():
    _slow_server.shutdown()
    _error_server.shutdown()


# --- Event Edge Cases ---

class TestEventEdgeCases(unittest.TestCase):
    def test_mode_boundary_035(self):
        """Mode exactly at 0.35 — should be normal, not elevated."""
        self.assertEqual(_zone(0.35), "normal")

    def test_mode_boundary_065(self):
        """Mode exactly at 0.65 — should be elevated, not crisis."""
        self.assertEqual(_zone(0.65), "elevated")

    def test_mode_boundary_crossing_035(self):
        """Crossing 0.35 threshold."""
        prev = GateSnapshot(mode=0.35, mode_zone="normal", visible=["a"], suppressed=[])
        curr = GateSnapshot(mode=0.36, mode_zone="elevated", visible=["a"], suppressed=[], timestamp=1.0)
        events = detect_events(prev, curr)
        zones = [e for e in events if e.event_type == "mode_zone_change"]
        self.assertEqual(len(zones), 1)

    def test_mode_same_zone_no_event(self):
        """Mode changes but stays in same zone — no zone_change event."""
        prev = GateSnapshot(mode=0.10, mode_zone="normal", visible=["a"], suppressed=[])
        curr = GateSnapshot(mode=0.30, mode_zone="normal", visible=["a"], suppressed=[], timestamp=1.0)
        events = detect_events(prev, curr)
        self.assertEqual(len(events), 0)

    def test_empty_tool_lists(self):
        """Both snapshots have no tools — no events."""
        prev = GateSnapshot(mode=0.1, mode_zone="normal", visible=[], suppressed=[])
        curr = GateSnapshot(mode=0.1, mode_zone="normal", visible=[], suppressed=[], timestamp=1.0)
        events = detect_events(prev, curr)
        self.assertEqual(len(events), 0)

    def test_tool_appears_for_first_time(self):
        """New tool appears in visible — not a 'restored' event (was never suppressed)."""
        prev = GateSnapshot(mode=0.1, mode_zone="normal", visible=["a"], suppressed=[])
        curr = GateSnapshot(mode=0.1, mode_zone="normal", visible=["a", "b"], suppressed=[], timestamp=1.0)
        events = detect_events(prev, curr)
        restored = [e for e in events if e.event_type == "tool_restored"]
        self.assertEqual(len(restored), 0)

    def test_simultaneous_suppress_and_restore(self):
        """One tool suppressed, another restored in same poll."""
        prev = GateSnapshot(mode=0.5, mode_zone="elevated", visible=["a"], suppressed=["b"])
        curr = GateSnapshot(mode=0.5, mode_zone="elevated", visible=["b"], suppressed=["a"], timestamp=1.0)
        events = detect_events(prev, curr)
        types = [e.event_type for e in events]
        self.assertIn("tool_suppressed", types)
        self.assertIn("tool_restored", types)

    def test_crisis_to_normal_mass_restore(self):
        """Mode drops from crisis to normal — all tools restored."""
        prev = GateSnapshot(mode=0.9, mode_zone="crisis", visible=["a"], suppressed=["b", "c", "d"])
        curr = GateSnapshot(mode=0.1, mode_zone="normal", visible=["a", "b", "c", "d"], suppressed=[], timestamp=1.0)
        events = detect_events(prev, curr)
        restored = [e for e in events if e.event_type == "tool_restored"]
        self.assertEqual(len(restored), 3)

    def test_event_json_round_trip(self):
        """Event serializes to JSON and back."""
        event = GateEvent("test", 1000.0, 0.5, "elevated", {"key": "val"})
        j = event.to_json()
        parsed = json.loads(j)
        self.assertEqual(parsed["event"], "test")
        self.assertEqual(parsed["mode"], 0.5)
        self.assertEqual(parsed["key"], "val")

    def test_snapshot_from_empty_filter(self):
        """Filter response with no tools."""
        snap = snapshot_from_filter({"visible": [], "suppressed": [], "mode_zone": "normal"}, 0.0)
        self.assertEqual(snap.visible, [])
        self.assertEqual(snap.suppressed, [])


# --- Dispatcher Edge Cases ---

class TestDispatcherEdgeCases(unittest.TestCase):
    def test_500_error_target(self):
        """Target returns 500 — delivery marked as failure."""
        dispatcher = WebhookDispatcher()
        dispatcher.add_target(f"http://127.0.0.1:{ERROR_PORT}/hook")
        event = GateEvent("test", time.time(), 0.1, "normal")
        results = dispatcher.dispatch(event)
        self.assertEqual(len(results), 1)
        self.assertFalse(results[0].success)
        self.assertEqual(results[0].status, 500)

    def test_slow_target_still_delivers(self):
        """Slow target — delivery succeeds but takes time."""
        _slow_received.clear()
        dispatcher = WebhookDispatcher()
        dispatcher.add_target(f"http://127.0.0.1:{SLOW_PORT}/hook")
        event = GateEvent("slow_test", time.time(), 0.5, "elevated")
        results = dispatcher.dispatch(event)
        self.assertTrue(results[0].success)
        self.assertEqual(len(_slow_received), 1)

    def test_no_targets_no_deliveries(self):
        """No registered targets — dispatch returns empty."""
        dispatcher = WebhookDispatcher()
        event = GateEvent("orphan", time.time(), 0.1, "normal")
        results = dispatcher.dispatch(event)
        self.assertEqual(len(results), 0)

    def test_dispatch_all_empty_list(self):
        """dispatch_all with empty event list."""
        dispatcher = WebhookDispatcher()
        dispatcher.add_target(f"http://127.0.0.1:{SLOW_PORT}/hook")
        results = dispatcher.dispatch_all([])
        self.assertEqual(len(results), 0)

    def test_on_deliver_callback(self):
        """on_deliver callback fires for each delivery."""
        callbacks = []
        dispatcher = WebhookDispatcher()
        dispatcher.add_target(f"http://127.0.0.1:{SLOW_PORT}/hook")
        dispatcher.on_deliver = lambda r: callbacks.append(r)
        event = GateEvent("cb_test", time.time(), 0.1, "normal")
        dispatcher.dispatch(event)
        self.assertEqual(len(callbacks), 1)


# --- Watcher Edge Cases ---

class TestWatcherEdgeCases(unittest.TestCase):
    def test_poll_unreachable_server(self):
        """Watcher handles unreachable gate-server gracefully."""
        watcher = GateWatcher("http://127.0.0.1:19999", mode=0.1)
        events = watcher.poll_once()
        self.assertEqual(events, [])
        self.assertEqual(watcher.poll_count, 0)  # failed poll doesn't count

    def test_stop_flag(self):
        watcher = GateWatcher("http://127.0.0.1:19999")
        watcher.stop()
        self.assertFalse(watcher._running)


if __name__ == "__main__":
    unittest.main()
