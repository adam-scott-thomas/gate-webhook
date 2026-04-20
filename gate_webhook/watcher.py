"""Gate watcher — polls gate-server, detects changes, fires webhooks.

The main loop:
  1. Poll gate-server's /v1/filter at the configured mode
  2. Compare to previous snapshot
  3. Detect events (zone changes, tool suppression/restoration)
  4. Dispatch events to registered webhooks
"""

from __future__ import annotations

import json
import time
import urllib.request
import urllib.error

from gate_webhook.events import GateSnapshot, detect_events, snapshot_from_filter
from gate_webhook.dispatcher import WebhookDispatcher


class GateWatcher:
    """Polls gate-server and dispatches webhook events on changes."""

    def __init__(self, server_url: str = "http://localhost:8090",
                 poll_interval: float = 2.0,
                 mode: float = 0.1):
        self.server_url = server_url.rstrip("/")
        self.poll_interval = poll_interval
        self.mode = mode
        self.dispatcher = WebhookDispatcher()
        self._prev_snapshot: GateSnapshot | None = None
        self._running = False
        self.poll_count = 0
        self.event_count = 0

    def add_webhook(self, url: str, events: list[str] | None = None,
                    headers: dict[str, str] | None = None) -> None:
        """Register a webhook endpoint."""
        self.dispatcher.add_target(url, events, headers)

    def poll_once(self) -> list:
        """Poll gate-server once, detect events, dispatch webhooks."""
        filter_data = self._fetch_filter()
        if filter_data is None:
            return []

        curr = snapshot_from_filter(filter_data, self.mode)
        events = detect_events(self._prev_snapshot, curr)
        self._prev_snapshot = curr
        self.poll_count += 1

        if events:
            self.event_count += len(events)
            self.dispatcher.dispatch_all(events)

        return events

    def run(self):
        """Run the polling loop until stopped."""
        self._running = True
        ts = time.strftime("%H:%M:%S")
        print(f"[{ts}] gate-webhook watching {self.server_url} (poll every {self.poll_interval}s)")

        try:
            while self._running:
                events = self.poll_once()
                for e in events:
                    ts = time.strftime("%H:%M:%S")
                    print(f"[{ts}] {e.event_type}: {json.dumps(e.detail)}")
                time.sleep(self.poll_interval)
        except KeyboardInterrupt:
            print("\ngate-webhook stopped.")
            self._running = False

    def stop(self):
        self._running = False

    def _fetch_filter(self) -> dict | None:
        """GET filter results from gate-server."""
        url = f"{self.server_url}/v1/filter"
        body = json.dumps({"mode": self.mode}).encode()
        req = urllib.request.Request(url, data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        try:
            resp = urllib.request.urlopen(req, timeout=5)
            return json.loads(resp.read())
        except (urllib.error.URLError, urllib.error.HTTPError):
            return None
