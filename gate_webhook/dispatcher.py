"""Webhook dispatcher — sends events to registered endpoints.

Supports multiple webhook URLs with optional event type filters.
Uses stdlib urllib for HTTP POST. Retries once on failure.
"""

from __future__ import annotations

import json
import urllib.request
import urllib.error
import time
from dataclasses import dataclass, field
from typing import Callable

from gate_webhook.events import GateEvent


@dataclass
class WebhookTarget:
    """A registered webhook endpoint."""
    url: str
    events: list[str] = field(default_factory=list)  # empty = all events
    headers: dict[str, str] = field(default_factory=dict)
    max_retries: int = 1
    timeout: float = 5.0


@dataclass
class DeliveryResult:
    """Result of attempting to deliver a webhook."""
    target_url: str
    event_type: str
    status: int
    success: bool
    attempt: int = 1
    error: str = ""
    timestamp: float = 0.0

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = time.time()


class WebhookDispatcher:
    """Sends Gate events to registered webhook endpoints."""

    def __init__(self):
        self.targets: list[WebhookTarget] = []
        self.delivery_log: list[DeliveryResult] = []
        self.on_deliver: Callable[[DeliveryResult], None] | None = None

    def add_target(self, url: str, events: list[str] | None = None,
                   headers: dict[str, str] | None = None) -> None:
        """Register a webhook endpoint."""
        self.targets.append(WebhookTarget(
            url=url,
            events=events or [],
            headers=headers or {},
        ))

    def dispatch(self, event: GateEvent) -> list[DeliveryResult]:
        """Send an event to all matching targets."""
        results = []
        for target in self.targets:
            if target.events and event.event_type not in target.events:
                continue
            result = self._deliver(target, event)
            results.append(result)
            self.delivery_log.append(result)
            if self.on_deliver:
                self.on_deliver(result)
        return results

    def dispatch_all(self, events: list[GateEvent]) -> list[DeliveryResult]:
        """Send multiple events."""
        results = []
        for event in events:
            results.extend(self.dispatch(event))
        return results

    def _deliver(self, target: WebhookTarget, event: GateEvent) -> DeliveryResult:
        """POST the event to a target URL with retry."""
        payload = event.to_json().encode()

        for attempt in range(1, target.max_retries + 2):
            try:
                req = urllib.request.Request(target.url, data=payload, method="POST")
                req.add_header("Content-Type", "application/json")
                req.add_header("User-Agent", "gate-webhook/0.1.0")
                req.add_header("X-Gate-Event", event.event_type)
                for k, v in target.headers.items():
                    req.add_header(k, v)

                resp = urllib.request.urlopen(req, timeout=target.timeout)
                return DeliveryResult(
                    target_url=target.url,
                    event_type=event.event_type,
                    status=resp.status,
                    success=True,
                    attempt=attempt,
                )
            except urllib.error.HTTPError as e:
                if attempt > target.max_retries:
                    return DeliveryResult(
                        target_url=target.url,
                        event_type=event.event_type,
                        status=e.code,
                        success=False,
                        attempt=attempt,
                        error=str(e),
                    )
            except urllib.error.URLError as e:
                if attempt > target.max_retries:
                    return DeliveryResult(
                        target_url=target.url,
                        event_type=event.event_type,
                        status=0,
                        success=False,
                        attempt=attempt,
                        error=str(e.reason),
                    )

        # Should not reach here, but just in case
        return DeliveryResult(
            target_url=target.url,
            event_type=event.event_type,
            status=0,
            success=False,
            error="max retries exceeded",
        )

    @property
    def success_count(self) -> int:
        return sum(1 for d in self.delivery_log if d.success)

    @property
    def failure_count(self) -> int:
        return sum(1 for d in self.delivery_log if not d.success)
