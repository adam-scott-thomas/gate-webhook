# gate-webhook Integration

## Architecture

```
gate-server (:8090)  ←poll←  gate-webhook (watcher)  →POST→  Slack/PagerDuty/custom
      |                           |
   /v1/filter               detect events:
   at interval              - mode_zone_change
                            - tool_suppressed
                            - tool_restored
```

Pull-based: polls gate-server, compares snapshots, fires webhooks on change.
No gate-server modification required.

## Events

| Event | Fires When | Detail |
|-------|-----------|--------|
| mode_zone_change | Mode crosses a threshold | previous_zone, direction |
| tool_suppressed | A visible tool becomes suppressed | tool_name |
| tool_restored | A suppressed tool becomes visible | tool_name |

## Webhook Payload

```json
{
  "event": "tool_suppressed",
  "timestamp": 1712808000.0,
  "iso_time": "2026-04-11T06:00:00Z",
  "mode": 0.50,
  "mode_zone": "elevated",
  "tool_name": "deploy"
}
```

Headers: `Content-Type: application/json`, `X-Gate-Event: tool_suppressed`

## Usage

```bash
python -m gate_webhook --server http://localhost:8090 --mode 0.5 \
  --webhook https://hooks.slack.com/services/XXX \
  --webhook https://events.pagerduty.com/v2/enqueue
```

## Connections

- **gate-server** (Layer 1): polled for filter state
- **gate-metrics**: could consume webhook events as metric increments
- **gate-compliance**: webhook delivery log feeds audit trail
- **gate-dashboard**: could register as webhook target for live alerts
