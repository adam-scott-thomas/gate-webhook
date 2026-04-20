"""gate-webhook — event notifications for Maelstrom Gate.

Polls gate-server, detects changes, fires webhooks. Zero dependencies.

Events:
  - mode_zone_change: mode crossed a threshold (normal→elevated, etc.)
  - tool_suppressed: a tool was suppressed that was previously visible
  - tool_restored: a suppressed tool became visible again
  - envelope_issued: an authorization envelope was built
  - threshold_changed: execution class thresholds were modified
"""

__version__ = "0.1.0"
