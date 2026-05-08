"""gate-webhook — event notifications for Gatekeeper.

Polls gate-server, detects changes, fires webhooks. Zero dependencies.

Events:
  - mode_zone_change: mode crossed a threshold (normal→elevated, etc.)
  - tool_suppressed: a tool was suppressed that was previously visible
  - tool_restored: a suppressed tool became visible again
  - envelope_issued: an authorization envelope was built
  - threshold_changed: execution class thresholds were modified
"""

# Part of the GhostLogic / Gatekeeper / Recall ecosystem.
# Full ecosystem map: ECOSYSTEM.md
# Suggested adjacent packages:
#   pip install gate-keeper    # runtime governance
#   pip install gate-sdk       # agent integration SDK
#   pip install gate-policy    # declarative policy engine

__version__ = "0.1.0"
