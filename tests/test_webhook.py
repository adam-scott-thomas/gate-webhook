"""Tests for gate-webhook — events, dispatcher, watcher."""

import json
import threading
import time
import unittest
from http.server import HTTPServer, BaseHTTPRequestHandler

from maelstrom_gate import zone as _zone_from_mode
from gate_webhook.events import GateSnapshot, GateEvent, detect_events, snapshot_from_filter
from gate_webhook.dispatcher import WebhookDispatcher, WebhookTarget
from gate_webhook.watcher import GateWatcher

# --- Mock servers ---

_mock_tools = []
_mock_thresholds = {"external_action": 0.65, "state_mutation": 0.65, "high_impact": 0.35}
_webhook_received = []


class MockGateHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self._read_body()
        if self.path == "/v1/tools":
            _mock_tools.extend(body.get("tools", []))
            self._json(200, {"registered": len(body.get("tools", []))})
        elif self.path == "/v1/filter":
            mode = body.get("mode", 0.0)
            zone = _zone_from_mode(mode)
            visible, suppressed = [], []
            for t in _mock_tools:
                cls = t.get("execution_class", "read_only")
                th = _mock_thresholds.get(cls)
                if th is not None and mode > th:
                    suppressed.append(t)
                else:
                    visible.append(t)
            self._json(200, {"visible": visible, "suppressed": suppressed, "mode": mode, "mode_zone": zone})
        else:
            self._json(404, {})

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(length)) if length > 0 else {}

    def _json(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args): pass


class MockWebhookHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length > 0 else {}
        _webhook_received.append({
            "event": self.headers.get("X-Gate-Event", ""),
            "body": body,
        })
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args): pass


GATE_PORT = 18094
WEBHOOK_PORT = 18095
GATE_URL = f"http://127.0.0.1:{GATE_PORT}"
WEBHOOK_URL = f"http://127.0.0.1:{WEBHOOK_PORT}/hook"


def setUpModule():
    _mock_tools.clear()
    _mock_tools.extend([
        {"name": "read_file", "execution_class": "read_only"},
        {"name": "deploy", "execution_class": "high_impact"},
    ])
    _webhook_received.clear()

    global _gate_server, _webhook_server
    _gate_server = HTTPServer(("127.0.0.1", GATE_PORT), MockGateHandler)
    _webhook_server = HTTPServer(("127.0.0.1", WEBHOOK_PORT), MockWebhookHandler)
    threading.Thread(target=_gate_server.serve_forever, daemon=True).start()
    threading.Thread(target=_webhook_server.serve_forever, daemon=True).start()
    time.sleep(0.2)


def tearDownModule():
    _gate_server.shutdown()
    _webhook_server.shutdown()


# --- Event Detection Tests ---

class TestEvents(unittest.TestCase):
    def test_no_events_on_first_snapshot(self):
        curr = GateSnapshot(mode=0.1, mode_zone="normal", visible=["a"], suppressed=[])
        events = detect_events(None, curr)
        self.assertEqual(events, [])

    def test_zone_change_detected(self):
        prev = GateSnapshot(mode=0.1, mode_zone="normal", visible=["a"], suppressed=[])
        curr = GateSnapshot(mode=0.5, mode_zone="elevated", visible=["a"], suppressed=[], timestamp=1.0)
        events = detect_events(prev, curr)
        types = [e.event_type for e in events]
        self.assertIn("mode_zone_change", types)
        zc = next(e for e in events if e.event_type == "mode_zone_change")
        self.assertEqual(zc.detail["previous_zone"], "normal")
        self.assertEqual(zc.detail["direction"], "escalation")

    def test_de_escalation_detected(self):
        prev = GateSnapshot(mode=0.9, mode_zone="crisis", visible=[], suppressed=["a"])
        curr = GateSnapshot(mode=0.1, mode_zone="normal", visible=["a"], suppressed=[], timestamp=1.0)
        events = detect_events(prev, curr)
        zc = next(e for e in events if e.event_type == "mode_zone_change")
        self.assertEqual(zc.detail["direction"], "de-escalation")

    def test_tool_suppressed_detected(self):
        prev = GateSnapshot(mode=0.1, mode_zone="normal", visible=["a", "b"], suppressed=[])
        curr = GateSnapshot(mode=0.5, mode_zone="elevated", visible=["a"], suppressed=["b"], timestamp=1.0)
        events = detect_events(prev, curr)
        types = [e.event_type for e in events]
        self.assertIn("tool_suppressed", types)
        ts_event = next(e for e in events if e.event_type == "tool_suppressed")
        self.assertEqual(ts_event.detail["tool_name"], "b")

    def test_tool_restored_detected(self):
        prev = GateSnapshot(mode=0.5, mode_zone="elevated", visible=["a"], suppressed=["b"])
        curr = GateSnapshot(mode=0.1, mode_zone="normal", visible=["a", "b"], suppressed=[], timestamp=1.0)
        events = detect_events(prev, curr)
        types = [e.event_type for e in events]
        self.assertIn("tool_restored", types)

    def test_no_change_no_events(self):
        snap = GateSnapshot(mode=0.1, mode_zone="normal", visible=["a"], suppressed=[])
        events = detect_events(snap, snap)
        self.assertEqual(events, [])

    def test_snapshot_from_filter(self):
        resp = {
            "visible": [{"name": "a", "execution_class": "read_only"}],
            "suppressed": [{"name": "b", "execution_class": "high_impact"}],
            "mode_zone": "elevated",
        }
        snap = snapshot_from_filter(resp, 0.5)
        self.assertEqual(snap.visible, ["a"])
        self.assertEqual(snap.suppressed, ["b"])
        self.assertEqual(snap.mode_zone, "elevated")

    def test_event_serialization(self):
        event = GateEvent("test_event", 1000.0, 0.5, "elevated", {"key": "val"})
        d = event.to_dict()
        self.assertEqual(d["event"], "test_event")
        self.assertEqual(d["key"], "val")
        j = event.to_json()
        self.assertIn("test_event", j)

    def test_multiple_tools_suppressed(self):
        prev = GateSnapshot(mode=0.1, mode_zone="normal", visible=["a", "b", "c"], suppressed=[])
        curr = GateSnapshot(mode=0.9, mode_zone="crisis", visible=["a"], suppressed=["b", "c"], timestamp=1.0)
        events = detect_events(prev, curr)
        sup = [e for e in events if e.event_type == "tool_suppressed"]
        self.assertEqual(len(sup), 2)


# --- Dispatcher Tests ---

class TestDispatcher(unittest.TestCase):
    def setUp(self):
        _webhook_received.clear()

    def test_dispatch_to_webhook(self):
        dispatcher = WebhookDispatcher()
        dispatcher.add_target(WEBHOOK_URL)
        event = GateEvent("mode_zone_change", time.time(), 0.5, "elevated", {"test": True})
        results = dispatcher.dispatch(event)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].success)
        self.assertEqual(len(_webhook_received), 1)
        self.assertEqual(_webhook_received[0]["event"], "mode_zone_change")

    def test_event_type_filter(self):
        dispatcher = WebhookDispatcher()
        dispatcher.add_target(WEBHOOK_URL, events=["tool_suppressed"])
        # This event should NOT be dispatched (wrong type)
        event = GateEvent("mode_zone_change", time.time(), 0.5, "elevated")
        results = dispatcher.dispatch(event)
        self.assertEqual(len(results), 0)
        self.assertEqual(len(_webhook_received), 0)

    def test_event_type_match(self):
        dispatcher = WebhookDispatcher()
        dispatcher.add_target(WEBHOOK_URL, events=["tool_suppressed"])
        event = GateEvent("tool_suppressed", time.time(), 0.5, "elevated", {"tool_name": "deploy"})
        results = dispatcher.dispatch(event)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].success)

    def test_unreachable_target(self):
        dispatcher = WebhookDispatcher()
        dispatcher.add_target("http://127.0.0.1:19999/nope")
        event = GateEvent("test", time.time(), 0.1, "normal")
        results = dispatcher.dispatch(event)
        self.assertEqual(len(results), 1)
        self.assertFalse(results[0].success)

    def test_multiple_targets(self):
        dispatcher = WebhookDispatcher()
        dispatcher.add_target(WEBHOOK_URL)
        dispatcher.add_target(WEBHOOK_URL)  # same URL twice for testing
        event = GateEvent("test", time.time(), 0.1, "normal")
        results = dispatcher.dispatch_all([event])
        self.assertEqual(len(results), 2)

    def test_delivery_counts(self):
        dispatcher = WebhookDispatcher()
        dispatcher.add_target(WEBHOOK_URL)
        dispatcher.add_target("http://127.0.0.1:19999/nope")
        event = GateEvent("test", time.time(), 0.1, "normal")
        dispatcher.dispatch(event)
        self.assertEqual(dispatcher.success_count, 1)
        self.assertEqual(dispatcher.failure_count, 1)


# --- Watcher Tests ---

class TestWatcher(unittest.TestCase):
    def test_poll_once_no_change(self):
        watcher = GateWatcher(GATE_URL, mode=0.1)
        events1 = watcher.poll_once()
        self.assertEqual(events1, [])  # first poll, no prev
        events2 = watcher.poll_once()
        self.assertEqual(events2, [])  # same state

    def test_poll_detects_mode_change(self):
        watcher = GateWatcher(GATE_URL, mode=0.1)
        watcher.poll_once()  # establish baseline
        watcher.mode = 0.5  # change mode
        events = watcher.poll_once()
        types = [e.event_type for e in events]
        self.assertIn("mode_zone_change", types)

    def test_poll_detects_suppression(self):
        watcher = GateWatcher(GATE_URL, mode=0.1)
        watcher.poll_once()  # baseline: both tools visible
        watcher.mode = 0.5  # deploy should now be suppressed
        events = watcher.poll_once()
        sup = [e for e in events if e.event_type == "tool_suppressed"]
        self.assertTrue(len(sup) > 0)

    def test_webhook_target(self):
        _webhook_received.clear()
        watcher = GateWatcher(GATE_URL, mode=0.1)
        watcher.add_webhook(WEBHOOK_URL)
        watcher.poll_once()  # baseline
        watcher.mode = 0.5  # trigger events
        watcher.poll_once()
        # Webhooks should have been called
        self.assertTrue(len(_webhook_received) > 0)

    def test_poll_count(self):
        watcher = GateWatcher(GATE_URL, mode=0.1)
        watcher.poll_once()
        watcher.poll_once()
        watcher.poll_once()
        self.assertEqual(watcher.poll_count, 3)


if __name__ == "__main__":
    unittest.main()
