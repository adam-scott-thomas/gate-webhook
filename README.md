# gate-webhook

[![status](https://img.shields.io/badge/status-v0.1.0-blue)]()
[![tests](https://img.shields.io/badge/tests-17_passing-brightgreen)]()
[![license](https://img.shields.io/badge/license-Apache_2.0-green)]()

> Event notifications for Maelstrom Gate. Polls gate-server, fires webhooks on
> change.

A long-running watcher that snapshots gate state, diffs against the previous
snapshot, and POSTs JSON events to any number of webhook URLs. Stdlib only.

## Install

```bash
pip install gate-webhook  # once published
# or from source:
pip install -e .
```

## Run

```bash
gate-webhook \
  --server http://localhost:8090 \
  --mode 0.5 \
  --interval 2.0 \
  --webhook https://hooks.slack.com/services/XXX \
  --webhook https://pagerduty.example.com/event
```

## Events fired

| Event | Trigger |
|-------|---------|
| `mode_zone_change` | mode crossed a threshold (normal → elevated, etc.) |
| `tool_suppressed` | tool previously visible was suppressed |
| `tool_restored` | suppressed tool became visible |
| `envelope_issued` | server built a new authorization envelope |
| `threshold_changed` | execution class thresholds were modified |

## Event payload

```json
{
  "event": "mode_zone_change",
  "timestamp": "2026-04-22T14:20:11Z",
  "previous": {"mode": 0.2, "zone": "normal"},
  "current":  {"mode": 0.85, "zone": "crisis"},
  "details": {...}
}
```

## Programmatic use

```python
from gate_webhook import GateWatcher

watcher = GateWatcher(server_url="http://localhost:8090", poll_interval=2.0)
watcher.add_webhook("https://example.com/gate-events")
watcher.on_event("tool_suppressed", lambda e: log.warning("suppressed: %s", e))
watcher.run()
```

## Compliance bridge

`gate_webhook.compliance_bridge` feeds the same events into `gate-compliance`'s
audit store, so the webhook watcher doubles as an audit pipeline when both are
installed.

## Tests

```bash
pytest tests/
```

17 tests across watcher polling, event diffing, dispatcher retries, and the
compliance bridge.

## How it fits

Layer 3 (observability) in [Maelstrom Gate](https://github.com/adam-scott-thomas/maelstrom-gate).
Depends on `maelstrom-gate`. Consumes `gate-server`. Optionally feeds
`gate-compliance`.

## License

Apache-2.0.
